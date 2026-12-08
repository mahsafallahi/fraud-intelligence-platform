"""Rate limits, quotas, headers and the one-worker rule (Phase 9, docs/phase9_design.md §3).

Synthetic; runs in CI. A fake clock makes every boundary exact (no sleeps).
"""

import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

from src.security.clock import FakeClock
from src.security.keys import KeyStore, create_key
from src.security.ratelimit import AskGate, Busy, Limit, RateLimiter
from tests.conftest import PROJECT_ROOT


@pytest.fixture
def env(secure_app, tmp_path):
    clock = FakeClock()                                        # 2026-12-01 00:00 UTC
    store = tmp_path / "api_keys.json"
    keys = {name: create_key(store, name, ["score", "model_info"], "analyst", clock=clock)
            for name in ("reviewer-a", "reviewer-b")}
    config = secure_app.state.security
    config.keys, config.clock, config.limiter = KeyStore(store, clock=clock), clock, RateLimiter(clock)
    return clock, keys, TestClient(secure_app)


@pytest.fixture(scope="module")
def body(security_synthetic):
    t = security_synthetic[1].iloc[3]
    return {"card_key": t.card_key, "trans_ts": "2020-12-01T10:11:12", "amt": 25.0,
            "category": "travel", "merch_lat": 41.12, "merch_long": -77.65}


def post(client, key, body):
    return client.post("/score", json=body, headers={"Authorization": f"Bearer {key}"})


def test_burst_of_10_then_429_then_refill(env, body):
    clock, keys, client = env
    for i in range(10):
        r = post(client, keys["reviewer-a"], body)
        assert r.status_code == 200, i
        assert r.headers["RateLimit-Limit"] == "10"
        assert r.headers["RateLimit-Remaining"] == str(9 - i)
    r = post(client, keys["reviewer-a"], body)
    assert r.status_code == 429 and r.json() == {"code": "rate_limited"}
    assert r.headers["Retry-After"] == "1" and "RateLimit-Reset" in r.headers
    clock.advance(1)
    assert post(client, keys["reviewer-a"], body).status_code == 200
    assert post(client, keys["reviewer-a"], body).status_code == 429


def test_keys_are_isolated(env, body):
    clock, keys, client = env
    for _ in range(11):
        post(client, keys["reviewer-a"], body)
    assert post(client, keys["reviewer-b"], body).status_code == 200


def test_global_bucket_limits_all_keys_together():
    clock = FakeClock()
    lim = RateLimiter(clock)
    per_key, glob = Limit(100.0, 100), Limit(15.0, 30)        # per-key limits never bind here
    results = [lim.check(f"k{i}", "/score", per_key, 1000, glob).ok for i in range(4) for _ in range(10)]
    assert sum(results) == 30                                  # 40 requests, 4 keys, global burst 30
    clock.advance(1)
    assert sum(lim.check(f"k{i}", "/score", per_key, 1000, glob).ok for i in range(4) for _ in range(10)) == 15


def test_daily_quota_and_reset_at_midnight_utc():
    clock = FakeClock(start=1_796_169_600.0 - 3600)            # 23:00 UTC
    lim = RateLimiter(clock)
    big = Limit(1000.0, 2000)
    assert all(lim.check("k", "/score", big, 1000, None).ok for _ in range(1000))
    d = lim.check("k", "/score", big, 1000, None)
    assert (d.ok, d.code, d.retry_after) == (False, "quota_exceeded", 3600)
    assert lim.check("other", "/score", big, 1000, None).ok    # per key
    clock.advance(3600)                                        # 00:00 UTC
    assert lim.check("k", "/score", big, 1000, None).ok


def test_quota_exceeded_over_http(env, body):
    clock, keys, client = env
    h = {"Authorization": f"Bearer {keys['reviewer-a']}"}
    statuses = []
    for _ in range(101):
        statuses.append(client.get("/model-info", headers=h).status_code)
        clock.advance(10)                                      # 6/min sustained
    assert statuses[:100].count(200) + statuses[:100].count(429) == 100
    assert statuses[-1] == 429


def test_failed_key_checks_are_limited_per_address(env, body):
    clock, keys, client = env
    bad = {"Authorization": "Bearer fip_000000000000_" + "x" * 43}
    codes = [client.post("/score", json=body, headers=bad).status_code for _ in range(31)]
    assert codes[:30] == [401] * 30 and codes[30] == 429
    clock.advance(2)
    assert client.post("/score", json=body, headers=bad).status_code == 401


def test_ask_gate_runs_one_and_queues_two():
    gate = AskGate(concurrency=1, queue=2)
    for _ in range(3):
        gate.enter()
    with pytest.raises(Busy):
        gate.enter()
    gate.leave()
    gate.enter()


def test_ask_gate_serialises_work():
    gate, running, peak, lock = AskGate(), [0], [0], threading.Lock()

    def job():
        gate.enter()
        try:
            with gate.slot():
                with lock:
                    running[0] += 1
                    peak[0] = max(peak[0], running[0])
                time.sleep(0.02)
                with lock:
                    running[0] -= 1
        finally:
            gate.leave()

    threads = [threading.Thread(target=job) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert peak[0] == 1 and gate.inside == 0


def test_dockerfile_runs_exactly_one_worker():
    text = (PROJECT_ROOT / "docker" / "api" / "Dockerfile").read_text(encoding="utf-8")
    cmd = re.search(r"^CMD (\[.*\])$", text, re.M).group(1)
    args = eval(cmd)  # noqa: S307 - a JSON-style list literal from our own Dockerfile
    assert args[args.index("--workers") + 1] == "1"
    assert re.search(r"UVICORN_WORKERS=1\b", text)
