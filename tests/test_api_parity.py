"""Training-serving parity on REAL test-period transactions (local only).

Offline side: build_features() on the whole Gold frame (fraud_dev.duckdb),
scored in one batch by the bundle's booster, exactly as notebook 04 scored the
test period. Online side: the API, one request per transaction.

Sample (seed 42, chosen from offline scores only, never from labels):
  2,000 random test-period rows + every offline alert (raw prob >= threshold)
  + every row within +-5% of the threshold + every same-second row.
is_fraud and gender are dropped right after loading and never used.

Pass rules (decided 2026-11-19):
- in process (.venv): features exact; raw log-odds, raw and calibrated
  probability exact; alert flags and top-3 reasons 100% identical.
- container (Linux; docker exec on all rows, and 1,000 rows over HTTP with API_URL + API_KEY):
  raw log-odds exact; probabilities may differ
  only at float rounding level (<= 1e-12); flags and reasons 100% identical.
The measured maxima and the latency are printed (run with -s to see them).
"""

import json
import os
import time
import urllib.request

import duckdb
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from src.api.bundle import load_bundle
from src.api.main import create_app
from src.api.scoring import score_features
from src.models.features import FINAL_COLUMNS, build_features, load_model_frame
from src.models.split import TEST, assign_split
from tests.conftest import BUNDLE_DIR, GOLD_DEV_DB, SERVING_DB

pytestmark = pytest.mark.gold

N_RANDOM = 2000
NEAR = 0.05            # relative band around the threshold
CONTAINER_PROB_TOL = 1e-12
P99_LIMIT_MS = 200


@pytest.fixture(scope="module")
def offline():
    bundle = load_bundle(BUNDLE_DIR)
    frame = load_model_frame(GOLD_DEV_DB).drop(columns=["is_fraud", "gender"])
    features = build_features(frame)
    test = (assign_split(frame["trans_ts"]) == TEST).to_numpy()
    X = features.loc[test, FINAL_COLUMNS]
    rows = frame.loc[test, ["trans_num", "card_key", "trans_ts", "amt", "category"]].copy()
    rows["raw_score"] = bundle.booster.predict(X, raw_score=True)
    rows["probability_raw"] = bundle.booster.predict(X)
    rows["probability_calibrated"] = bundle.calibrator.predict(rows["probability_raw"].to_numpy())
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        coords = con.execute("""select trans_num, merch_lat, merch_long from fact_transactions
                                where trans_ts >= '2020-10-01'""").df()
    rows = rows.merge(coords, on="trans_num", how="left", validate="1:1").set_index(X.index)
    assert rows["merch_lat"].notna().all()

    thr = bundle.threshold
    rng = np.random.default_rng(42)
    pick = set(rng.choice(rows.index, size=N_RANDOM, replace=False))
    pick |= set(rows.index[rows["probability_raw"] >= thr])
    pick |= set(rows.index[(rows["probability_raw"] - thr).abs() <= NEAR * thr])
    pick |= set(rows.index[rows.duplicated(["card_key", "trans_ts"], keep=False)])
    sample = rows.loc[sorted(pick)]
    return bundle, X.loc[sample.index], sample


def request_body(r) -> dict:
    return {"card_key": r.card_key, "trans_ts": r.trans_ts.isoformat(), "amt": float(r.amt),
            "category": r.category, "merch_lat": float(r.merch_lat), "merch_long": float(r.merch_long)}


def offline_reasons(bundle, X, idx):
    return score_features(bundle, X.loc[[idx]]).reasons


def summarise(label, latencies, diffs, n):
    lat = np.array(latencies)
    print(f"\n[{label}] rows compared: {n:,}")
    for k, v in diffs.items():
        print(f"  max |diff| {k}: {v:.3e}")
    print(f"  latency ms: p50 {np.percentile(lat, 50):.1f} | p95 {np.percentile(lat, 95):.1f} | "
          f"p99 {np.percentile(lat, 99):.1f} | max {lat.max():.1f}")
    return np.percentile(lat, 99)


def test_in_process_api_equals_offline(offline):
    bundle, X, sample = offline
    from src.api.scoring import new_row_features

    app = create_app(BUNDLE_DIR, SERVING_DB)
    client = TestClient(app)
    store = app.state.store
    latencies, max_diff = [], {"raw_score": 0.0, "probability_raw": 0.0, "probability_calibrated": 0.0}
    try:
        for r in sample.itertuples():
            req = request_body(r)
            x = new_row_features(store, FINAL_COLUMNS, card_key=r.card_key,
                                 trans_ts=r.trans_ts.to_pydatetime(), amt=r.amt, category=r.category,
                                 merch_lat=r.merch_lat, merch_long=r.merch_long)
            pd.testing.assert_frame_equal(x.reset_index(drop=True), X.loc[[r.Index]].reset_index(drop=True),
                                          check_exact=True)
            t0 = time.perf_counter()
            resp = client.post("/score", json=req)
            latencies.append(1000 * (time.perf_counter() - t0))
            assert resp.status_code == 200, resp.text
            body = resp.json()
            for k in max_diff:
                max_diff[k] = max(max_diff[k], abs(body[k] - getattr(r, k)))
                assert body[k] == getattr(r, k), (r.trans_num, k, body[k], getattr(r, k))
            assert body["alert"] == bool(r.probability_raw >= bundle.threshold)
            assert body["reasons"] == offline_reasons(bundle, X, r.Index)
    finally:
        store.close()
    p99 = summarise("in process", latencies, max_diff, len(sample))
    print(f"  alerts in sample: {int((sample['probability_raw'] >= bundle.threshold).sum())}")
    assert p99 <= P99_LIMIT_MS


# ---------------------------------------------------------------- container (Phase 9, step A9)
# Since Phase 9 every request needs an API key and one key may score 1/s (burst 10) and
# 1,000 times per UTC day, so the ~3,000-row container check is split (owner's decision,
# 2026-12-13): (1) parity on ALL rows inside the running API container with docker exec
# (same image and Linux build, scoring code only, no HTTP); (2) 1,000 rows over HTTP with an
# analyst key from API_KEY, paced by Retry-After, through the full security layer, for the
# analyst response and the p99 latency. Environment: API_URL, API_KEY (never printed),
# API_CONTAINER (default fraud-platform-api-1).

IN_CONTAINER = """
import json, sys
from datetime import datetime
from src.api.bundle import load_bundle
from src.api.history import SnapshotStore
from src.api.scoring import score_transaction
bundle, store = load_bundle("/app/models/F"), SnapshotStore("/data/serving.duckdb")
out = []
for r in json.load(sys.stdin):
    s = score_transaction(bundle, store, card_key=r["card_key"], trans_ts=datetime.fromisoformat(r["trans_ts"]),
                          amt=r["amt"], category=r["category"], merch_lat=r["merch_lat"], merch_long=r["merch_long"])
    out.append({"raw_score": s.raw_score, "probability_raw": s.probability_raw,
                "probability_calibrated": s.probability_calibrated, "alert": s.alert, "reasons": s.reasons})
store.close()
json.dump(out, sys.stdout)
"""


def compare(bundle, X, rows, outputs):
    """Max |diff| per number, and counts of alert and reason mismatches (container rules)."""
    max_diff = {"raw_score": 0.0, "probability_raw": 0.0, "probability_calibrated": 0.0}
    flags = reasons = 0
    for r, body in zip(rows, outputs):
        for k in max_diff:
            max_diff[k] = max(max_diff[k], abs(body[k] - getattr(r, k)))
        flags += body["alert"] != bool(r.probability_raw >= bundle.threshold)
        off = offline_reasons(bundle, X, r.Index)
        same = [(a["feature"], a["value"]) for a in body["reasons"]] == [(b["feature"], b["value"]) for b in off]
        close = all(abs(a["contribution"] - b["contribution"]) <= CONTAINER_PROB_TOL
                    for a, b in zip(body["reasons"], off))
        reasons += not (same and close)
    return max_diff, flags, reasons


def assert_container_rules(max_diff, flags, reasons):
    assert flags == 0 and reasons == 0
    assert max_diff["raw_score"] == 0.0
    assert max_diff["probability_raw"] <= CONTAINER_PROB_TOL
    assert max_diff["probability_calibrated"] <= CONTAINER_PROB_TOL


@pytest.mark.container
def test_container_scoring_equals_offline_on_all_rows(offline):
    """(1) Every sample row scored inside the running API container (docker exec, no HTTP)."""
    import subprocess
    bundle, X, sample = offline
    rows = list(sample.itertuples())
    name = os.environ.get("API_CONTAINER", "fraud-platform-api-1")
    run = subprocess.run(["docker", "exec", "-i", name, "python", "-c", IN_CONTAINER],
                         input=json.dumps([request_body(r) for r in rows]), capture_output=True,
                         text=True, timeout=1800)
    assert run.returncode == 0, run.stderr[-2000:]
    outputs = json.loads(run.stdout)
    assert len(outputs) == len(rows)
    max_diff, flags, reasons = compare(bundle, X, rows, outputs)
    print(f"\n[container, docker exec] rows compared: {len(rows):,}")
    for k, v in max_diff.items():
        print(f"  max |diff| {k}: {v:.3e}")
    print(f"  alert flag mismatches: {flags} | reason mismatches: {reasons}")
    assert_container_rules(max_diff, flags, reasons)


N_HTTP = 1000


@pytest.mark.container
def test_container_http_analyst_response_and_p99(offline):
    """(2) 1,000 rows over HTTP with the analyst key, paced by Retry-After; latency counts
    only the answered requests (not the waits)."""
    import urllib.error
    key = os.environ.get("API_KEY")
    if not key:
        pytest.skip("container: API_KEY is not set")
    bundle, X, sample = offline
    rows = list(sample.itertuples())[:N_HTTP]
    url = os.environ["API_URL"].rstrip("/") + "/score"
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
    latencies, outputs, waits = [], [], 0
    for r in rows:
        data = json.dumps(request_body(r)).encode()
        while True:
            req = urllib.request.Request(url, data=data, headers=headers)
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    body = json.loads(resp.read())
                latencies.append(1000 * (time.perf_counter() - t0))
                break
            except urllib.error.HTTPError as e:
                with e:                                     # close it, or -W error fails on cleanup
                    err = json.loads(e.read())
                assert e.code == 429 and err == {"code": "rate_limited"}, (e.code, err)
                waits += 1
                time.sleep(float(e.headers["Retry-After"]))
        assert set(body) == {"request_id", "client_ref", "model_version", "raw_score", "probability_raw",
                             "probability_calibrated", "alert", "threshold", "reasons"}
        outputs.append(body)
    max_diff, flags, reasons = compare(bundle, X, rows, outputs)
    p99 = summarise("container, HTTP analyst tier", latencies, max_diff, len(rows))
    print(f"  alert flag mismatches: {flags} | reason mismatches: {reasons} | 429 waits: {waits}")
    assert_container_rules(max_diff, flags, reasons)
    assert len(latencies) == N_HTTP
    assert p99 <= P99_LIMIT_MS
