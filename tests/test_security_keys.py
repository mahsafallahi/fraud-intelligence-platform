"""Per-user API keys (Phase 9, docs/phase9_design.md §2, tests 1–8). Synthetic; runs in CI.

Every key is created in tmp_path and never leaves the test (rule H4).
"""

import hmac
import io
import json
import logging

import pytest
from fastapi.testclient import TestClient

from src.security.clock import FakeClock
from src.security.ratelimit import RateLimiter
from src.security.keys import (KEY_RE, KeyStore, KeyStoreError, create_key, list_keys, read_store,
                               revoke_key, rotate_key)
from tests.conftest import load_script


class Env:
    def __init__(self, app, tmp_path):
        self.clock = FakeClock()
        self.store = tmp_path / "api_keys.json"
        self.public = create_key(self.store, "reviewer-1", ["score"], "public", clock=self.clock)
        self.analyst = create_key(self.store, "analyst-1", ["score", "model_info"], "analyst", clock=self.clock)
        self.ask_only = create_key(self.store, "reviewer-2", ["ask"], "public", clock=self.clock)
        self.config = app.state.security
        self.config.keys = KeyStore(self.store, clock=self.clock)
        self.config.clock = self.clock
        self.config.limiter = RateLimiter(self.clock)          # fresh buckets per test
        self.client = TestClient(app)

    def score(self, key, body, scheme="Bearer"):
        headers = {} if key is None else {"Authorization": f"{scheme} {key}"}
        return self.client.post("/score", json=body, headers=headers)


@pytest.fixture
def env(secure_app, tmp_path):
    return Env(secure_app, tmp_path)


@pytest.fixture(scope="module")
def body(security_synthetic):
    t = security_synthetic[1].iloc[3]
    return {"card_key": t.card_key, "trans_ts": "2020-12-01T10:11:12", "amt": 25.0,
            "category": "travel", "merch_lat": 41.12, "merch_long": -77.65}


def key_id(key: str) -> str:
    return KEY_RE.match(key).group(1)


def secret(key: str) -> str:
    return KEY_RE.match(key).group(2)


def log_lines(caplog) -> list[dict]:
    return [json.loads(r.getMessage()) for r in caplog.records if r.name == "fraud_api"]


def test_key_format_is_60_characters_and_matches_the_regex(env):
    for key in (env.public, env.analyst):
        assert len(key) == 60 and KEY_RE.match(key)


def test_valid_key_is_accepted_and_never_echoed(env, body):
    r = env.score(env.analyst, body)
    assert r.status_code == 200
    assert env.analyst not in r.text and secret(env.analyst) not in r.text
    assert all(secret(env.analyst) not in v for v in r.headers.values())


@pytest.mark.parametrize("case", ["missing", "basic", "malformed", "unknown", "wrong_secret"])
def test_bad_keys_get_the_same_401(env, body, case, caplog):
    good = env.public
    key, scheme = {"missing": (None, "Bearer"), "basic": (good, "Basic"),
                   "malformed": (good[:-1], "Bearer"),
                   "unknown": ("fip_" + "0" * 12 + "_" + secret(good), "Bearer"),
                   "wrong_secret": (good[:-1] + ("A" if good[-1] != "A" else "B"), "Bearer")}[case]
    with caplog.at_level(logging.INFO, logger="fraud_api"):
        r = env.score(key, body, scheme)
    assert r.status_code == 401
    assert r.content == b'{"code":"invalid_api_key"}'
    assert r.headers["WWW-Authenticate"] == "Bearer"
    expected_reason = {"basic": "malformed"}.get(case, case)
    assert log_lines(caplog)[-1]["auth"] == expected_reason


def test_revoked_key_is_refused_within_two_seconds(env, body, caplog):
    assert env.score(env.public, body).status_code == 200
    out = io.StringIO()
    cli = load_script("api_keys")
    assert cli.main(["--store", str(env.store), "revoke", "--key-id", key_id(env.public)], out=out) == 0
    assert env.public not in out.getvalue()
    env.clock.advance(1)
    with caplog.at_level(logging.INFO, logger="fraud_api"):
        r = env.score(env.public, body)
    assert r.status_code == 401 and log_lines(caplog)[-1]["auth"] == "revoked"
    assert env.score(env.analyst, body).status_code == 200      # other keys unaffected


def test_expired_key_is_refused(env, body, caplog):
    env.clock.advance(90 * 86400)
    with caplog.at_level(logging.INFO, logger="fraud_api"):
        r = env.score(env.public, body)
    assert r.status_code == 401 and log_lines(caplog)[-1]["auth"] == "expired"


def test_rotation_keeps_both_keys_for_24_hours(env, body, caplog):
    new = rotate_key(env.store, key_id(env.public), clock=env.clock)
    env.clock.advance(1)
    assert env.score(env.public, body).status_code == 200
    assert env.score(new, body).status_code == 200
    env.clock.advance(24 * 3600)
    with caplog.at_level(logging.INFO, logger="fraud_api"):
        assert env.score(env.public, body).status_code == 401
    assert log_lines(caplog)[-1]["auth"] == "expired"
    assert env.score(new, body).status_code == 200


def test_key_without_the_scope_gets_403(env, body):
    r = env.score(env.ask_only, body)
    assert r.status_code == 403 and r.json() == {"code": "insufficient_scope"}
    assert env.client.get("/model-info", headers={"Authorization": f"Bearer {env.public}"}).status_code == 403
    assert env.client.get("/model-info", headers={"Authorization": f"Bearer {env.analyst}"}).status_code == 200


def test_health_needs_no_key_and_unknown_paths_need_one(env):
    assert env.client.get("/health").status_code == 200
    assert env.client.get("/docs").status_code == 401


def test_store_holds_no_plaintext_secret(env):
    text = env.store.read_text(encoding="utf-8")
    for key in (env.public, env.analyst, env.ask_only):
        assert secret(key) not in text and key not in text
    assert all("secret_sha256" not in row for row in list_keys(env.store, clock=env.clock))


def test_corrupt_store_after_startup_keeps_the_last_good_copy(env, body):
    events = []
    env.config.keys.on_event = events.append
    env.store.write_text("{not json", encoding="utf-8")
    env.clock.advance(1)
    assert env.score(env.public, body).status_code == 200
    assert events == [{"event": "key_store_invalid"}]


def test_missing_or_corrupt_store_at_startup_stops_the_app(tmp_path, monkeypatch):
    from src.api.main import create_app_from_env
    monkeypatch.delenv("KEY_STORE_PATH", raising=False)
    with pytest.raises(RuntimeError, match="KEY_STORE_PATH"):
        create_app_from_env()
    bad = tmp_path / "api_keys.json"
    bad.write_text("{not json", encoding="utf-8")
    monkeypatch.setenv("KEY_STORE_PATH", str(bad))
    with pytest.raises(KeyStoreError):
        create_app_from_env()
    monkeypatch.setenv("KEY_STORE_PATH", str(tmp_path / "missing.json"))
    with pytest.raises(KeyStoreError):
        create_app_from_env()


def test_one_compare_digest_per_request_and_byte_identical_401s(env, body, monkeypatch):
    """Change F: the same work for every outcome, the same answer for every failure."""
    revoked = create_key(env.store, "reviewer-3", ["score"], "public", clock=env.clock)
    expired = create_key(env.store, "reviewer-4", ["score"], "public", days=1, clock=env.clock)
    revoke_key(env.store, key_id(revoked), clock=env.clock)
    env.clock.advance(86400 + 1)
    calls = []
    real = hmac.compare_digest
    monkeypatch.setattr(hmac, "compare_digest", lambda a, b: calls.append(1) or real(a, b))
    cases = {"valid": env.analyst, "unknown": "fip_" + "f" * 12 + "_" + secret(env.public),
             "malformed": "not-a-key", "wrong_secret": env.public[:-1] + ("A" if env.public[-1] != "A" else "B"),
             "revoked": revoked, "expired": expired}
    failures = []
    for name, key in cases.items():
        calls.clear()
        r = env.score(key, body)
        assert len(calls) == 1, name
        if name == "valid":
            assert r.status_code == 200
        else:
            headers = {k: v for k, v in r.headers.items() if k.lower() != "x-request-id"}
            failures.append((r.status_code, r.content, sorted(headers.items())))
    assert len(failures) == 5 and len(set(map(repr, failures))) == 1
    assert failures[0][0] == 401


def test_cli_creates_lists_and_rejects_bad_input(tmp_path):
    cli = load_script("api_keys")
    store = tmp_path / "keys.json"
    out = io.StringIO()
    assert cli.main(["--store", str(store), "create", "--owner", "reviewer-9", "--scopes", "score,ask",
                     "--tier", "public"], out=out) == 0
    printed = [line for line in out.getvalue().splitlines() if KEY_RE.match(line)]
    assert len(printed) == 1
    rec = read_store(store)[key_id(printed[0])]
    assert rec["scopes"] == ["score", "ask"] and rec["owner"] == "reviewer-9"
    out = io.StringIO()
    assert cli.main(["--store", str(store), "list"], out=out) == 0
    assert secret(printed[0]) not in out.getvalue() and rec["secret_sha256"] not in out.getvalue()
    for bad in (["--owner", "someone@example.com", "--scopes", "score", "--tier", "public"],
                ["--owner", "reviewer-9", "--scopes", "admin", "--tier", "public"],
                ["--owner", "reviewer-9", "--scopes", "score", "--tier", "public", "--days", "366"]):
        assert cli.main(["--store", str(store), "create", *bad], out=io.StringIO()) == 2
