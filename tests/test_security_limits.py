"""Body, content-type, amount and time limits; the error table (Phase 9, docs/phase9_design.md §5).

Synthetic; runs in CI. /ask limits (question length, LLM timeout) are tested with the
assistant in tests/test_assistant.py.
"""

import json
import time

import pytest
from fastapi.testclient import TestClient

from src.security.clock import FakeClock
from src.security.keys import KeyStore, create_key
from src.security.ratelimit import RateLimiter


@pytest.fixture
def env(secure_app, tmp_path):
    clock = FakeClock()
    store = tmp_path / "api_keys.json"
    key = create_key(store, "reviewer-1", ["score", "model_info"], "analyst", clock=clock)
    config = secure_app.state.security
    config.keys, config.clock, config.limiter = KeyStore(store, clock=clock), clock, RateLimiter(clock)
    return TestClient(secure_app), {"Authorization": f"Bearer {key}"}


@pytest.fixture(scope="module")
def body(security_synthetic):
    t = security_synthetic[1].iloc[3]
    return {"card_key": t.card_key, "trans_ts": "2020-12-01T10:11:12", "amt": 25.0,
            "category": "travel", "merch_lat": 41.12, "merch_long": -77.65}


def padded(body: dict, total: int) -> bytes:
    """`body` as compact JSON with client_ref spaces padded to exactly `total` bytes."""
    base = json.dumps({**body, "client_ref": ""}, separators=(",", ":")).encode()
    raw = json.dumps({**body, "client_ref": ""}, separators=(",", ":"))
    out = raw.replace('"client_ref":""', '"client_ref":""' + " " * (total - len(base)))
    assert len(out.encode()) == total
    return out.encode()


def test_4096_bytes_pass_the_size_check_and_4097_get_413(env, body):
    client, h = env
    ok = client.post("/score", content=padded(body, 4096), headers={**h, "Content-Type": "application/json"})
    assert ok.status_code == 200
    big = client.post("/score", content=padded(body, 4097), headers={**h, "Content-Type": "application/json"})
    assert big.status_code == 413 and big.json() == {"code": "payload_too_large"}


def test_chunked_body_over_the_limit_gets_413(env, body):
    client, h = env

    def chunks():
        yield b'{"card_key":"'
        for _ in range(9):
            yield b"0" * 512
        yield b'"}'
    r = client.post("/score", content=chunks(), headers={**h, "Content-Type": "application/json"})
    assert "content-length" not in {k.lower() for k in r.request.headers}
    assert r.status_code == 413


def test_wrong_content_type_gets_415(env, body):
    client, h = env
    r = client.post("/score", content=json.dumps(body), headers={**h, "Content-Type": "text/plain"})
    assert r.status_code == 415 and r.json() == {"code": "unsupported_media_type"}


def test_amount_upper_bound(env, body):
    client, h = env
    assert client.post("/score", json={**body, "amt": 100_000}, headers=h).status_code == 200
    r = client.post("/score", json={**body, "amt": 100_000.01}, headers=h)
    assert r.status_code == 422 and r.json()["code"] == "validation_error"


def test_slow_scorer_gets_504(secure_app, env, body, monkeypatch):
    import src.api.main as main
    client, h = env
    real = main.score_transaction

    def slow(*a, **k):
        time.sleep(0.5)
        return real(*a, **k)
    monkeypatch.setattr(main, "score_transaction", slow)
    # the timeout is bound when the route is built: rebuild a second app with a short one
    from src.api.main import API_ROUTES, create_app
    from src.security.layer import SecurityConfig
    from tests.conftest import BUNDLE_DIR
    cfg = secure_app.state.security
    fast = create_app(BUNDLE_DIR, secure_app.state.store.path, score_timeout=0.1,
                      security=SecurityConfig(keys=cfg.keys, routes=API_ROUTES, log=cfg.log, clock=cfg.clock))
    try:
        r = TestClient(fast).post("/score", json=body, headers=h)
        assert r.status_code == 504 and r.json() == {"code": "timeout"}
    finally:
        fast.state.store.close()


@pytest.mark.parametrize("change", [
    {"amt": 4321.987}, {"card_key": "e" * 32}, {"trans_ts": "2021-06-01T00:00:47"},
    {"merch_lat": 123.4567891}, {"category": "CANARYCAT"},
])
def test_error_bodies_hold_only_code_and_detail_and_no_submitted_value(env, body, change):
    client, h = env
    bad = {**body, **change}
    if "amt" in change:
        bad["amt"] = 4321.987e3                           # over the bound
    r = client.post("/score", json=bad, headers=h)
    assert r.status_code == 422
    assert set(r.json()) <= {"code", "detail"}
    text = r.text
    for value in change.values():
        assert str(value) not in text
    assert "2021-06-01" not in text and "4321987" not in text
