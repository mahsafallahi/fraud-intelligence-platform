"""Replay transactions day by day on a simulated clock (Phase 8, item 5). No Docker.

    # round 1 dry check on validation (pre-test rows only; no pre-registration needed)
    .venv/Scripts/python.exe scripts/replay.py --dry-run-validation --speed batch
    # round 2: the pre-registered runs over the test quarter (need the pushed pre-registration)
    .venv/Scripts/python.exe scripts/replay.py --run primary --speed batch
    .venv/Scripts/python.exe scripts/replay.py --run sensitivity --speed batch
    # demo speed through the serving path; --days limits the run (S3 equality days)
    .venv/Scripts/python.exe scripts/replay.py --run primary --speed demo --days 2020-10-01

Writes data/replay/<run>-<speed>/replay.duckdb (git-ignored; this process is its only
writer). Timestamps are never shifted. Alerts: probability_raw >= the frozen threshold.
Prints counts only; no labels or outcomes are printed for the test quarter.
"""

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.api.history import SnapshotStore  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.config import Config, from_prereg  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.engine import ApiScorer, Replay  # noqa: E402
from src.replay.shadow import make_jobs  # noqa: E402
from src.replay.store import Store  # noqa: E402

BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
REFERENCE = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"
OUT_ROOT = PROJECT_ROOT / "data" / "replay"
VALIDATION = ("2020-07-01 00:00:00", "2020-09-23 23:59:59", 1000)


def config_for(args) -> Config:
    if args.dry_run_validation:
        start, end, expected = VALIDATION
        cfg = Config().with_window(start, end, expected_champion_alerts=expected,
                                   run="dryrun-validation", decision_dates=(), equality_days=())
        return cfg
    prereg.require_pushed()
    return from_prereg(prereg.load(), args.run)


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--run", choices=["primary", "sensitivity"])
    g.add_argument("--dry-run-validation", action="store_true")
    ap.add_argument("--speed", choices=["batch", "demo", "live"], default="batch")
    ap.add_argument("--seconds-per-day", type=float, default=None)
    ap.add_argument("--days", nargs="*", help="replay only these days (equality checks)")
    ap.add_argument("--api-url", help="score through a running API (fail-open on outages)")
    ap.add_argument("--out", help="output folder name under data/replay/")
    ap.add_argument("--no-resume", action="store_true")
    ap.add_argument("--champion-only", action="store_true",
                    help="no retraining or decisions: F alone over the window (stop condition S4)")
    args = ap.parse_args(argv)

    cfg = config_for(args)
    bundle = load_bundle(BUNDLE_DIR)
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    if reference["meta"]["bundle_id"] != bundle.bundle_id:
        raise SystemExit("PSI reference was built for another bundle")
    frame = model_frame(until=pd.Timestamp(cfg.end) + pd.Timedelta(seconds=1))
    runs = []
    windows = [(cfg.start, cfg.end)] if not args.days else [
        (str(pd.Timestamp(d)), str(pd.Timestamp(d) + pd.Timedelta(days=1, seconds=-1))) for d in args.days]
    suffix = ("-days" if args.days else "") + ("-champion" if args.champion_only else "")
    out = OUT_ROOT / (args.out or f"{cfg.run}-{args.speed}{suffix}")
    store = Store(out / "replay.duckdb")
    if args.no_resume:
        store.reset()               # a fresh run: no rows of an earlier run, registry included
    # the serving snapshot: the scoring path in demo / live, and the parity gate of every promotion
    full_run = not args.dry_run_validation and not args.days and not args.champion_only
    snapshot = (SnapshotStore(SERVING_DB)
                if (args.speed in ("demo", "live") and not args.api_url) or full_run else None)
    jobs = make_jobs(cfg, out / "bundles", snapshot) if full_run else []
    t0 = time.time()
    try:
        for start, end in windows:
            c = cfg if not args.days else cfg.with_window(start, end, expected_champion_alerts=None,
                                                          run=cfg.run, decision_dates=cfg.decision_dates,
                                                          equality_days=cfg.equality_days)
            r = Replay(cfg=c, frame=frame, champion=bundle, store=store, references={bundle.bundle_id: reference},
                       speed=args.speed, snapshot=snapshot, seconds_per_day=args.seconds_per_day,
                       api=ApiScorer(args.api_url) if args.api_url else None, jobs=jobs)
            r.run(resume=not args.no_resume and not args.days)
            if args.days:  # single days are independent windows, never resumed
                store.con.execute("delete from replay_state where key = 'last_finished_day'")
            runs.append((start, end))
        s = store.scores("champion")
        result = {"run": cfg.run, "speed": args.speed, "rows": int(len(s)),
                  "days": int(s["day"].nunique()), "seconds": round(time.time() - t0, 1)}
        if args.dry_run_validation:   # pre-test: alerts and labels may be shown
            result["alerts"] = int(s["alert"].sum())
            result["alerts_equal_threshold_rule"] = bool(
                (s["alert"] == (s["probability_raw"] >= bundle.threshold)).all())
            result["alarm_rows"] = int(len(store.alarms()))
    finally:
        store.close()
        if snapshot is not None:
            snapshot.close()
    print(json.dumps(result, indent=1))
    return result


if __name__ == "__main__":
    main()
