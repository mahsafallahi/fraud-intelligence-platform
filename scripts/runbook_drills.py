"""Operations runbook drills (Phase 8, item 10). Pre-test data only; no Docker.

    .venv/Scripts/python.exe scripts/runbook_drills.py drift
    .venv/Scripts/python.exe scripts/runbook_drills.py service-down
    .venv/Scripts/python.exe scripts/runbook_drills.py rollback

drift         The "+3 hours" control on validation (every transaction 3 hours later, features
              rebuilt): the pre-registered A1 alarm must fire, and the F1 feature warnings must
              point at `hour`; the unshifted validation period must fire nothing (negative control).
service-down  A local API (uvicorn, no Docker) scores validation day 2020-09-16 through the
              replay's HTTP scorer; the API process is killed at 10:00 and restarted at 12:00
              (simulated). Fail-open: nothing lost, the outage rows scored late, every score equal
              to the batch replay; the API log holds no card key (positive control included).
rollback      A pre-test challenger bundle (dry retrain, R = 2020-09-15) is served, then rolled
              back to models/F: /model-info must show each bundle_id, F's scores over HTTP must
              equal the batch replay exactly on 100 validation rows, and a bundle with one
              altered byte must stop the API at startup (fail fast).
The worse-model drill is step 4 of round 2 (scripts/worse_model_drill.py).
Results: data/replay/results/drill_<name>.json.
"""

import argparse
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.models.features import build_features  # noqa: E402
from src.monitoring import alarms  # noqa: E402
from src.monitoring.psi import F1, F2, SCORE, psi  # noqa: E402
from src.replay.config import Config  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.engine import ApiScorer, Replay  # noqa: E402
from src.replay.retrain import export_bundle, train_challenger  # noqa: E402
from src.replay.store import Store  # noqa: E402

BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
REFERENCE = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"
RESULTS = PROJECT_ROOT / "data" / "replay" / "results"
WORK = PROJECT_ROOT / "data" / "replay" / "drills"
DAY = pd.Timestamp("2020-09-16")
PORT = 8765


def write(name, result):
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / f"drill_{name}.json").write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1, default=str))


# ------------------------------------------------------------------ drift
def drift() -> dict:
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    bundle = load_bundle(BUNDLE_DIR)
    frame = model_frame().drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"])
    day = pd.to_datetime(frame["trans_ts"]).dt.normalize()
    val = ((day >= "2020-07-01") & (day <= "2020-09-23")).to_numpy()
    rules = Config().alarms
    out = {}
    for name, f in [("unshifted", frame), ("plus_3_hours", frame.assign(trans_ts=np.where(
            val, pd.to_datetime(frame["trans_ts"]) + pd.Timedelta(hours=3), pd.to_datetime(frame["trans_ts"]))))]:
        X = build_features(f)[val]
        X["score"] = bundle.booster.predict(X[bundle.columns])
        d = pd.to_datetime(f.loc[val, "trans_ts"]).dt.normalize().to_numpy()
        days = np.unique(d)
        fired = []
        for i in range(6, len(days)):
            w = (d >= days[i - 6]) & (d <= days[i])
            m = {"score_psi_7d": psi(ref["variables"][SCORE], X.loc[w, "score"]),
                 "feature_psi_7d": {c: psi(ref["variables"][c], X.loc[w, c]) for c in F1 + F2}}
            fired += alarms.evaluate(pd.Timestamp(days[i]).date(), m, rules)
        a1 = [a for a in fired if a["alarm"] == "A1"]
        out[name] = {"A1_days": len(a1), "first_A1": a1[0]["day"] if a1 else None,
                     "max_score_psi_7d": max([a["value"] for a in a1], default=None),
                     "warnings_by_variable": pd.Series([a["variable"] for a in fired if a["level"] == "warning"])
                                              .value_counts().to_dict()}
    out["pass"] = bool(out["unshifted"]["A1_days"] == 0 and out["plus_3_hours"]["A1_days"] > 0
                       and "hour" in out["plus_3_hours"]["warnings_by_variable"])
    return out


# ------------------------------------------------------------ the local API
def free(port) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


class Api:
    """uvicorn in a child process (no Docker); its log goes to a file for the privacy check."""

    def __init__(self, bundle_dir, log_path):
        self.bundle_dir, self.log_path, self.proc = Path(bundle_dir), Path(log_path), None

    def start(self, wait=60):
        if not free(PORT):
            raise SystemExit(f"port {PORT} is busy")
        env = {**os.environ, "BUNDLE_DIR": str(self.bundle_dir), "SNAPSHOT_PATH": str(SERVING_DB)}
        self.log = open(self.log_path, "ab")
        self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "src.api.main:create_app_from_env", "--factory",
                                      "--host", "127.0.0.1", "--port", str(PORT), "--no-access-log"],
                                     cwd=PROJECT_ROOT, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        t0 = time.time()
        while time.time() - t0 < wait:
            if self.proc.poll() is not None:
                self.log.close()
                return False                       # exited: fail fast at startup
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{PORT}/health", timeout=2) as r:
                    if r.status == 200:
                        return True
            except OSError:
                time.sleep(0.5)
        self.stop()
        raise SystemExit("API did not become healthy")

    def stop(self, wait=60):
        """Kill the whole process tree (the venv's python.exe starts a second process on
        Windows) and wait until the port is free (fixed in round 2: a child kept listening)."""
        if self.proc is not None and self.proc.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.proc.pid), "/T", "/F"], capture_output=True, timeout=60)
            else:
                self.proc.terminate()
            self.proc.wait(timeout=30)
        t0 = time.time()
        while not free(PORT) and time.time() - t0 < wait:
            time.sleep(0.5)
        if not free(PORT):
            raise SystemExit(f"port {PORT} still busy after stopping the API")
        if getattr(self, "log", None):
            self.log.close()

    def get(self, path):
        with urllib.request.urlopen(f"http://127.0.0.1:{PORT}{path}", timeout=10) as r:
            return json.loads(r.read())


def batch_day(frame, bundle, ref, folder) -> pd.DataFrame:
    store = Store(folder / "replay.duckdb")
    Replay(cfg=Config().with_window(DAY, DAY + pd.Timedelta(days=1, seconds=-1)), frame=frame, champion=bundle,
           store=store, references={bundle.bundle_id: ref}).run(resume=False)
    s = store.scores().set_index("trans_num")
    store.close()
    return s


def log_check(log_path, frame) -> dict:
    text = Path(log_path).read_text(encoding="utf-8", errors="replace")
    keys = frame.loc[pd.to_datetime(frame["trans_ts"]).dt.normalize() == DAY, "card_key"].unique()
    planted = f"control {keys[0]} control"
    return {"log_lines": text.count("\n"), "card_keys_found": int(sum(k in text for k in keys)),
            "positive_control_found": keys[0] in planted}


# ------------------------------------------------------------ service down
def service_down() -> dict:
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    bundle = load_bundle(BUNDLE_DIR)
    frame = model_frame()
    WORK.mkdir(parents=True, exist_ok=True)
    expected = batch_day(frame, bundle, ref, WORK / "service-down-batch")
    log_path = WORK / "service-down-api.log"
    log_path.unlink(missing_ok=True)
    api = Api(BUNDLE_DIR, log_path)
    down_at, up_at = DAY + pd.Timedelta(hours=10), DAY + pd.Timedelta(hours=12)
    events = {}

    def go_down(replay, now):
        api.stop()
        events["down_wall"] = time.time()

    def come_back(replay, now):
        events["restart_ok"] = api.start()
        events["up_wall"] = time.time()

    api.start()
    store = Store(WORK / "service-down-http" / "replay.duckdb")
    try:
        r = Replay(cfg=Config().with_window(DAY, DAY + pd.Timedelta(days=1, seconds=-1)), frame=frame,
                   champion=bundle, store=store, references={bundle.bundle_id: ref}, speed="demo",
                   api=ApiScorer(f"http://127.0.0.1:{PORT}", timeout=5),
                   jobs=[(down_at, "down", go_down), (up_at, "up", come_back)])
        r.run(resume=False)
        got = store.scores().set_index("trans_num")
    finally:
        store.close()
        api.stop()
    ts = pd.to_datetime(got["trans_ts"])
    in_outage = (ts >= down_at) & (ts < up_at)
    same = {k: int((got[k].astype(str) != expected.loc[got.index, k].astype(str)).sum())
            for k in ("raw_score", "probability_raw", "probability_calibrated", "alert", "reasons")}
    out = {"transactions": len(expected), "rows": len(got), "unscored_left": int((got["status"] == "unscored").sum()),
           "scored_late": int((got["status"] == "scored_late").sum()), "transactions_in_outage": int(in_outage.sum()),
           "late_rows_scored_after_restart": bool((pd.to_datetime(got.loc[got["status"] == "scored_late", "scored_at"])
                                                   >= up_at).all()),
           "score_mismatches_vs_batch": same, "restart_ok": events.get("restart_ok"),
           "outage_wall_seconds": round(events["up_wall"] - events["down_wall"], 1), **log_check(log_path, frame)}
    out["pass"] = bool(out["rows"] == out["transactions"] and out["unscored_left"] == 0
                       and out["scored_late"] == out["transactions_in_outage"] > 0
                       and out["late_rows_scored_after_restart"] and not any(same.values())
                       and out["card_keys_found"] == 0 and out["positive_control_found"])
    return out


# ---------------------------------------------------------------- rollback
def rollback() -> dict:
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    f_bundle = load_bundle(BUNDLE_DIR)
    frame = model_frame()
    WORK.mkdir(parents=True, exist_ok=True)
    t = train_challenger(frame, "2020-09-15", 14, k=329)                 # pre-test labels only
    ch_dir = export_bundle(t, WORK / "bundles", "F_challenger_dry")
    log_path = WORK / "rollback-api.log"
    log_path.unlink(missing_ok=True)
    out = {}

    api = Api(ch_dir, log_path)                                          # 1. the "promoted" challenger serves
    api.start()
    try:
        out["challenger_model_info_bundle_id"] = api.get("/model-info")["bundle_id"]
    finally:
        api.stop()

    api = Api(BUNDLE_DIR, log_path)                                      # 2. roll back to the previous bundle
    api.start()
    expected = batch_day(frame, f_bundle, ref, WORK / "rollback-batch")
    sample = expected.sample(100, random_state=42)
    try:
        out["rolled_back_model_info_bundle_id"] = api.get("/model-info")["bundle_id"]
        scorer = ApiScorer(f"http://127.0.0.1:{PORT}")
        rows = frame.set_index("trans_num").loc[sample.index]
        mism = 0
        for tn, r in rows.iterrows():
            res = scorer({"card_key": r["card_key"], "trans_ts": pd.Timestamp(r["trans_ts"]).to_pydatetime(),
                          "amt": float(r["amt"]), "category": r["category"],
                          "merch_lat": float(r["merch_lat"]), "merch_long": float(r["merch_long"])})
            mism += any(str(res[k]) != str(sample.loc[tn, k]) for k in
                        ("raw_score", "probability_raw", "probability_calibrated", "alert", "reasons"))
        out["rows_compared"], out["score_mismatches"] = len(rows), int(mism)
    finally:
        api.stop()

    bad = WORK / "bundles" / "F_tampered"                                # 3. an altered bundle never starts
    bad.mkdir(parents=True, exist_ok=True)
    for p in BUNDLE_DIR.iterdir():
        (bad / p.name).write_bytes(p.read_bytes())
    raw = (bad / "threshold.json").read_bytes()
    (bad / "threshold.json").write_bytes(raw.replace(b"0.2940968658100669", b"0.2940968658100668"))
    out["tampered_bundle_started"] = Api(bad, log_path).start(wait=60)
    out.update(log_check(log_path, frame))
    out["pass"] = bool(out["challenger_model_info_bundle_id"] == ch_dir.name
                       and out["rolled_back_model_info_bundle_id"] == f_bundle.bundle_id
                       and out["score_mismatches"] == 0 and out["tampered_bundle_started"] is False
                       and out["card_keys_found"] == 0)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("drill", choices=["drift", "service-down", "rollback"])
    args = ap.parse_args(argv)
    t0 = time.time()
    result = {"drift": drift, "service-down": service_down, "rollback": rollback}[args.drill]()
    result["wall_seconds"] = round(time.time() - t0, 1)
    write(args.drill.replace("-", "_"), result)
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
