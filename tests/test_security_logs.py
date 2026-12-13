"""Planted-value log test, in process (Phase 9, docs/phase9_design.md §6, stop S3). Synthetic; runs in CI.

Distinctive values are sent through every endpoint and error path; everything the app logs
(our logger, uvicorn, the root logger, stderr) is captured and searched in several
renderings. A positive control must find a planted value first, or no zero is trusted.
"""

import json
import logging
import re
import time

import pytest
from fastapi.testclient import TestClient

from src.security.clock import FakeClock
from src.security.keys import KEY_RE, KeyStore, create_key
from src.security.logs import ALLOWED, EventLogger, ForbiddenLogField
from src.security.ratelimit import RateLimiter

AMT, LAT, LONG, REF = 4321.987, 12.3456789, -98.7654321, "REF-CANARY-7731"
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
UNKNOWN_CARD = "c0ffee" + "0123456789abcdef0123456789"


def renderings(values) -> set[str]:
    out = set()
    for v in values:
        s = str(v)
        out |= {s, repr(v), json.dumps(v)}
    out |= {"4321.99", "4322", "4321.987", "12.3457", "-98.7654", "12.3456789", "-98.7654321"}
    return out


@pytest.fixture
def planted(secure_app, security_synthetic, tmp_path):
    clock = FakeClock()
    store = tmp_path / "api_keys.json"
    analyst = create_key(store, "analyst-1", ["score", "model_info"], "analyst", clock=clock)
    public = create_key(store, "reviewer-1", ["score"], "public", clock=clock)
    config = secure_app.state.security
    config.keys, config.clock, config.limiter = KeyStore(store, clock=clock), clock, RateLimiter(clock)
    t = security_synthetic[1].iloc[5]
    body = {"card_key": t.card_key, "trans_ts": "2020-12-01T10:13:47", "amt": AMT, "category": "travel",
            "merch_lat": LAT, "merch_long": LONG, "client_ref": REF}
    return TestClient(secure_app), analyst, public, body


def test_positive_control_finds_an_unfiltered_value(caplog, capfd):
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("unfiltered_control").warning("leak %s", REF)
    text = caplog.text + "".join(capfd.readouterr())
    assert text.count(REF) >= 1


def test_strict_logger_rejects_unknown_fields():
    log = EventLogger("strict_probe", strict=True)
    with pytest.raises(ForbiddenLogField):
        log({"event": "x", "card_key": "abc"})
    assert "card_key" not in ALLOWED and "question" not in ALLOWED and "amt" not in ALLOWED


def test_no_planted_value_in_any_log(planted, secure_app, monkeypatch, caplog, capfd):
    client, analyst, public, body = planted
    ha, hp = {"Authorization": f"Bearer {analyst}"}, {"Authorization": f"Bearer {public}"}
    statuses = []
    with caplog.at_level(logging.DEBUG):
        call = lambda r: statuses.append(r.status_code)
        call(client.post("/score", json=body, headers=ha))                            # 200
        call(client.get("/model-info", headers=ha))                                   # 200
        call(client.get("/health"))                                                   # 200
        call(client.post("/score", json=body))                                        # 401
        call(client.post("/score", json=body, headers={"Authorization": f"Bearer {analyst[:-2]}"}))  # 401
        call(client.get("/model-info", headers=hp))                                   # 403
        call(client.post("/score", content=json.dumps({**body, "pad": "x" * 5000}),
                         headers={**ha, "Content-Type": "application/json"}))         # 413
        call(client.post("/score", content=json.dumps(body), headers={**ha, "Content-Type": "text/plain"}))  # 415
        call(client.post("/score", json={**body, "amt": -AMT}, headers=ha))           # 422 validation
        call(client.post("/score", json={**body, "card_key": UNKNOWN_CARD}, headers=ha))  # 422 unknown card
        call(client.post("/score", json={**body, "trans_ts": "2021-03-04T10:13:47"}, headers=ha))  # 422 date
        for _ in range(12):
            call(client.post("/score", json=body, headers=ha))                        # ... 429
        monkeypatch.setattr(secure_app.state.store, "ping", lambda: (_ for _ in ()).throw(RuntimeError(REF)))
        call(client.get("/health"))                                                   # 503
        import src.api.main as main
        from src.api.main import API_ROUTES, create_app
        from src.security.layer import SecurityConfig
        from tests.conftest import BUNDLE_DIR
        real = main.score_transaction
        monkeypatch.setattr(main, "score_transaction", lambda *a, **k: (time.sleep(0.3), real(*a, **k))[1])
        cfg = secure_app.state.security
        cfg.limiter = RateLimiter(cfg.clock)
        slow = create_app(BUNDLE_DIR, secure_app.state.store.path, score_timeout=0.05,
                          security=SecurityConfig(keys=cfg.keys, routes=API_ROUTES, log=cfg.log, clock=cfg.clock))
        try:
            call(TestClient(slow).post("/score", json=body, headers=ha))             # 504
        finally:
            slow.state.store.close()
        time.sleep(0.4)        # let the abandoned scoring thread finish before reading the logs
    for code in (200, 401, 403, 413, 415, 422, 429, 503, 504):
        assert code in statuses, code
    text = caplog.text + "".join(capfd.readouterr())
    assert '"event":"request"' in text                     # the logs were captured at all
    text = UUID.sub("<uuid>", text)                         # random request ids could contain "4322"
    forbidden = renderings([body["card_key"], UNKNOWN_CARD, REF, "10:13:47", KEY_RE.match(analyst).group(2),
                            KEY_RE.match(public).group(2), analyst, public])
    found = sorted(v for v in forbidden if v in text)
    assert found == [], found
    assert KEY_RE.match(analyst).group(1) in text          # the key_id is allowed (and present)


# ---------------------------------------------------------------- container variant (Phase 9 A9, marker container)

@pytest.mark.container
def test_container_logs_hold_no_planted_value():
    """Planted values sent to the running API container (API_URL, API_KEY = an analyst key)
    never appear in `docker logs`. Positive control first: each answered request's
    X-Request-ID and the key's public key_id must be found in the captured logs.
    Run after the 1,000-request HTTP check, /score may answer 429 (daily quota): the planted
    bodies are still sent; the 413/415/422 paths are covered in process above."""
    import os
    import subprocess
    import urllib.error
    import urllib.request
    key = os.environ.get("API_KEY")
    if not key:
        pytest.skip("container: API_KEY is not set")
    base = os.environ["API_URL"].rstrip("/")
    name = os.environ.get("API_CONTAINER", "fraud-platform-api-1")
    since = subprocess.run(["docker", "exec", name, "date", "-u", "+%Y-%m-%dT%H:%M:%SZ"],
                           capture_output=True, text=True, check=True).stdout.strip()
    body = {"card_key": UNKNOWN_CARD, "trans_ts": "2020-12-01T10:13:47", "amt": AMT, "category": "travel",
            "merch_lat": LAT, "merch_long": LONG, "client_ref": REF}

    def call(method, path, data=None, auth=f"Bearer {key}", ctype="application/json"):
        headers = {"Content-Type": ctype}
        if auth is not None:
            headers["Authorization"] = auth
        req = urllib.request.Request(base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.headers.get("X-Request-ID")
        except urllib.error.HTTPError as e:
            with e:                                         # close it, or -W error fails on cleanup
                return e.code, e.headers.get("X-Request-ID")

    raw = json.dumps(body).encode()
    results = [call("GET", "/health", auth=None), call("GET", "/model-info"),
               call("POST", "/score", raw), call("POST", "/score", raw, auth=None),
               call("POST", "/score", raw, auth=f"Bearer {key[:-2]}xx"),
               call("POST", "/score", json.dumps({**body, "amt": -AMT}).encode()),
               call("POST", "/score", raw, ctype="text/plain")]
    statuses = [s for s, _ in results]
    assert 200 in statuses and 401 in statuses
    logs = subprocess.run(["docker", "logs", "--since", since, name], capture_output=True, text=True, check=True)
    text = logs.stdout + logs.stderr
    for status, rid in results:                              # positive control: capture works
        if status != 200 or rid is None:
            continue
        assert rid in text
    assert KEY_RE.match(key).group(1) in text                # the key_id is allowed and present
    text = UUID.sub("<uuid>", text)
    forbidden = renderings([UNKNOWN_CARD, REF, "10:13:47", KEY_RE.match(key).group(2), key])
    found = sorted(v for v in forbidden if v in text)
    print(f"\n[container logs] statuses {statuses}; captured {len(text.splitlines())} lines; planted values found: {len(found)}")
    assert found == []
