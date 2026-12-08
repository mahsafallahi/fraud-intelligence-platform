"""Response tiers, risk band, probe counter, /model-info for analysts only (Phase 9, docs/phase9_design.md §4).

CI tests use the synthetic snapshot. The gold test (stop S2, S5) runs the analyst tier on the
3,000 Phase 6 parity rows and compares it with in-process scoring.
"""

import json
import logging
import time

import numpy as np
import pytest
from fastapi.testclient import TestClient

from src.security.clock import FakeClock
from src.security.keys import KEY_RE, KeyStore, create_key
from src.security.probe import ELEVATED, ProbeCounter, risk_band
from src.security.ratelimit import Limit, RateLimiter
from tests.test_api_parity import offline, offline_reasons, request_body  # noqa: F401 (offline is a fixture)


@pytest.fixture
def env(secure_app, tmp_path):
    clock = FakeClock()
    store = tmp_path / "api_keys.json"
    keys = {"public": create_key(store, "reviewer-1", ["score", "model_info"], "public", clock=clock),
            "analyst": create_key(store, "analyst-1", ["score", "model_info"], "analyst", clock=clock)}
    config = secure_app.state.security
    config.keys, config.clock, config.limiter = KeyStore(store, clock=clock), clock, RateLimiter(clock)
    return clock, {k: {"Authorization": f"Bearer {v}"} for k, v in keys.items()}, TestClient(secure_app), keys


@pytest.fixture(scope="module")
def body(security_synthetic):
    t = security_synthetic[1].iloc[3]
    return {"card_key": t.card_key, "trans_ts": "2020-12-01T10:11:12", "amt": 25.0,
            "category": "travel", "merch_lat": 41.12, "merch_long": -77.65}


def test_public_tier_has_exactly_five_fields_and_no_numbers(env, body):
    _, h, client, _ = env
    r = client.post("/score", json=body, headers=h["public"])
    assert r.status_code == 200
    out = r.json()
    assert set(out) == {"request_id", "model_version", "alert", "risk_band", "reasons"}
    assert isinstance(out["alert"], bool) and out["risk_band"] in ("low", "elevated", "alert")
    assert all(isinstance(x, str) for x in out["reasons"])
    numbers = [v for k, v in out.items() if isinstance(v, (int, float)) and not isinstance(v, bool)]
    assert numbers == []
    assert "threshold" not in r.text and "probability" not in r.text and "contribution" not in r.text


def test_public_tier_rejects_client_ref(env, body):
    _, h, client, _ = env
    r = client.post("/score", json={**body, "client_ref": "x"}, headers=h["public"])
    assert r.status_code == 422 and r.json()["code"] == "validation_error"
    assert client.post("/score", json={**body, "client_ref": "x"}, headers=h["analyst"]).status_code == 200


def test_analyst_tier_equals_the_phase6_response(env, body, api):
    _, h, client, _ = env
    a = client.post("/score", json={**body, "client_ref": "r1"}, headers=h["analyst"]).json()
    b = api.post("/score", json={**body, "client_ref": "r1"}).json()
    a.pop("request_id"), b.pop("request_id")
    assert a == b


@pytest.mark.parametrize("p, band", [(0.0199999, "low"), (ELEVATED, "elevated"), (0.2940968658100668, "elevated"),
                                     (0.2940968658100669, "alert"), (0.9, "alert")])
def test_band_boundaries_are_inclusive(p, band):
    assert risk_band(p, 0.2940968658100669) == band


def test_public_band_matches_the_analyst_probability(env, security_synthetic):
    _, h, client, _ = env
    seen = set()
    for i in range(40):
        t = security_synthetic[1].iloc[i]
        req = {"card_key": t.card_key, "trans_ts": "2020-12-01T02:11:12", "amt": float(50 + 40 * i),
               "category": ["grocery_pos", "shopping_net", "misc_net", "travel"][i % 4],
               "merch_lat": 41.12, "merch_long": -77.65}
        env[0].advance(1)
        pub = client.post("/score", json=req, headers=h["public"]).json()
        ana = client.post("/score", json=req, headers=h["analyst"]).json()
        assert pub["risk_band"] == risk_band(ana["probability_raw"], ana["threshold"])
        assert pub["alert"] == ana["alert"] and pub["reasons"] == [r["feature"] for r in ana["reasons"]]
        seen.add(pub["risk_band"])
    assert len(seen) >= 2


def test_probe_counter_fires_at_21_within_the_hour():
    clock = FakeClock()
    pc = ProbeCounter(clock.time)
    counts = []
    for _ in range(21):
        counts.append(pc.count("k1", "a" * 32))
        clock.advance(60)
    assert counts[19] == 20 and counts[20] == 21
    assert pc.count("k2", "a" * 32) == 1 and pc.count("k1", "b" * 32) == 1     # per key, per card
    clock.advance(3600)
    assert pc.count("k1", "a" * 32) == 1                                         # the hour rolled over


def test_probe_suspect_is_logged_once_without_card_data(env, body, caplog):
    clock, h, client, keys = env
    with caplog.at_level(logging.INFO):
        for _ in range(22):
            clock.advance(2)
            assert client.post("/score", json=body, headers=h["analyst"]).status_code == 200
    lines = [json.loads(r.getMessage()) for r in caplog.records if '"probe_suspect"' in r.getMessage()]
    assert lines == [{"event": "probe_suspect", "request_id": lines[0]["request_id"],
                      "key_id": KEY_RE.match(keys["analyst"]).group(1), "probe_count": 21}]
    assert body["card_key"] not in caplog.text


def test_model_info_is_for_analyst_keys_only(env):
    _, h, client, _ = env
    assert client.get("/model-info", headers=h["public"]).status_code == 403
    assert client.get("/model-info", headers=h["analyst"]).status_code == 200


@pytest.mark.gold
def test_analyst_tier_parity_on_the_3000_rows_and_layer_overhead(offline, tmp_path):
    """S2: analyst /score equals in-process scoring exactly; S5: layer overhead p50 <= 5 ms."""
    from src.api.main import API_ROUTES, _log, create_app
    from src.security.layer import Route, SecurityConfig
    from tests.conftest import BUNDLE_DIR, SERVING_DB
    bundle, X, sample = offline
    clock = FakeClock()
    store = tmp_path / "api_keys.json"
    key = create_key(store, "analyst-1", ["score"], "analyst", clock=clock)
    routes = {**API_ROUTES, "/score": Route(scope="score", per_key=Limit(1e9, 10**9), daily=10**9,
                                            global_=None, body_limit=4096)}
    plain = create_app(BUNDLE_DIR, SERVING_DB)
    try:
        plain_client, lat_plain = TestClient(plain), []
        for r in sample.itertuples():
            t0 = time.perf_counter()
            plain_client.post("/score", json=request_body(r))
            lat_plain.append(time.perf_counter() - t0)
    finally:
        plain.state.store.close()
    app = create_app(BUNDLE_DIR, SERVING_DB, security=SecurityConfig(
        keys=KeyStore(store, clock=clock), routes=routes, log=_log, clock=clock))
    client, h, lat, worst = TestClient(app), {"Authorization": f"Bearer {key}"}, [], 0.0
    try:
        for r in sample.itertuples():
            t0 = time.perf_counter()
            resp = client.post("/score", json=request_body(r), headers=h)
            lat.append(time.perf_counter() - t0)
            assert resp.status_code == 200, resp.text
            out = resp.json()
            for k in ("raw_score", "probability_raw", "probability_calibrated"):
                worst = max(worst, abs(out[k] - getattr(r, k)))
                assert out[k] == getattr(r, k), (r.trans_num, k)
            assert out["alert"] == bool(r.probability_raw >= bundle.threshold)
            assert out["reasons"] == offline_reasons(bundle, X, r.Index)
    finally:
        app.state.store.close()
    overhead = 1000 * (np.percentile(lat, 50) - np.percentile(lat_plain, 50))
    print(f"\n[analyst tier] rows {len(sample):,}; max |diff| {worst:.3e}; "
          f"p50 plain {1000 * np.percentile(lat_plain, 50):.2f} ms, secured {1000 * np.percentile(lat, 50):.2f} ms, "
          f"overhead {overhead:.2f} ms")
    assert overhead <= 5.0
