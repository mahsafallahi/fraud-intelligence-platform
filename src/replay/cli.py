"""One simulated day of a pre-registered replay per call (Phase 9, step B1; design §9).

    python -m src.replay.cli check-prereg
    python -m src.replay.cli run-day --run primary --date 2020-10-01 --out airflow-primary
    python -m src.replay.cli run-day --run primary --date 2020-10-01 --out airflow-primary-champion --champion-only
    python -m src.replay.cli check-day --out airflow-primary --date 2020-10-01

The Airflow DAG `replay_daily` calls `run-day` once per data interval. The engine
(src/replay/engine.Replay) is unchanged: `run-day` gives it the window from the
pre-registered start up to the end of day D and resume=True, so it runs exactly day D.

Ordering. `run-day` refuses unless the store's `last_finished_day` is D - 1, or the
store is empty and D is the first day of the run. A day already finished (D <=
last_finished_day) is a no-op. Output: data/replay/<out>/ (never a plain run's folder).

State between days. The plain run keeps the challengers, the current champion and the
challengers' PSI references in memory, and the engine refuses to resume after a
scheduled job for that reason. A process per day therefore writes them after each day
to <out>/cli_state.json (bundle ids, since-times and bundle paths) and
<out>/references/<bundle_id>.json (psi.dumps: floats round-trip exactly), and
restores them before the next day. Only the jobs scheduled on day D are passed to the
engine; their order and effect inside the day are the engine's own. The state file
names the day it belongs to; a mismatch with the store stops the run.

Pre-registration. Inside the Airflow image there is no git, so the guard compares the
file's SHA-256 (LF line endings) with PREREG_SHA256, pinned here; a test checks that
the pinned value equals the committed file and origin/main. Where git and the
repository are available, the full Phase 8 check (require_pushed) runs as well.

Prints counts only (rows, days, seconds, peak memory); no label or outcome.
"""

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.replay import prereg  # noqa: E402

PREREG_SHA256 = "906c53b75765111ff80dd2f13cf71c88f4e7d82ec76a69411d2a5177960f40ca"
BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
REFERENCE = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"
OUT_ROOT = PROJECT_ROOT / "data" / "replay"
PLAIN_RUN_FOLDERS = frozenset({"primary-batch", "primary-batch-champion", "sensitivity-batch",
                               "primary-demo-days", "dryrun-validation-batch"})
STATE_FILE = "cli_state.json"
# exit code 2 (the DAG fails at once, no retry): ordering, state, pre-registration, and the
# engine's stop conditions (StopCondition: S4 and others; LabelLeak: S5)
FAIL_FAST = frozenset({"OrderError", "StateError", "PreregError", "StopCondition", "LabelLeak"})


class OrderError(RuntimeError):
    """The day is not the next day of the run."""


class StateError(RuntimeError):
    """cli_state.json and the store disagree."""


# ----------------------------------------------------------------- pre-registration
def git_available(root: Path = PROJECT_ROOT) -> bool:
    return shutil.which("git") is not None and (Path(root) / ".git").exists()


def check_prereg(path: Path = prereg.PREREG_PATH, pinned: str = PREREG_SHA256, use_git=None) -> dict:
    """The pre-registration must equal the pinned hash; with git, also origin/main (Phase 8 G3)."""
    path = Path(path)
    if not path.is_file():
        raise prereg.PreregError(f"pre-registration file not found: {path}")
    local = prereg.sha256_lf(path.read_bytes())
    if local != pinned:
        raise prereg.PreregError(f"pre-registration SHA-256 {local[:12]} differs from the pinned {pinned[:12]}")
    if use_git is None:
        use_git = git_available()
    if use_git:
        prereg.require_pushed(path)
    return {"prereg_sha256": local[:12], "checked_against": "pinned hash and origin/main" if use_git
            else "pinned hash"}


def guard(start, end) -> str | None:
    """model_frame's guard for the test quarter."""
    return check_prereg()["prereg_sha256"] if prereg.touches_test_quarter(start, end) else None


# ------------------------------------------------------------------------ memory
def peak_rss_mib() -> float | None:
    """Peak resident memory of this process (Windows: PeakWorkingSetSize; Linux: VmHWM)."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t), ("PagefileUsage", ctypes.c_size_t),
                        ("PeakPagefileUsage", ctypes.c_size_t)]
        c = Counters()
        c.cb = ctypes.sizeof(c)
        k32, psapi = ctypes.WinDLL("kernel32"), ctypes.WinDLL("psapi")
        k32.GetCurrentProcess.restype = wintypes.HANDLE
        psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(c), c.cb):
            return None
        return round(c.PeakWorkingSetSize / 2**20, 1)
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        return None
    return None


# ------------------------------------------------------------------------- state
def _rel(path: Path) -> str:
    path = Path(path).resolve()
    try:
        return path.relative_to(PROJECT_ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def _abs(text: str) -> Path:
    p = Path(text)
    return p if p.is_absolute() else PROJECT_ROOT / p


def save_state(out: Path, replay, day, bundle_paths: dict) -> None:
    from src.monitoring.psi import dumps
    refs = Path(out) / "references"
    refs.mkdir(parents=True, exist_ok=True)
    for bid, ref in replay.references.items():
        target = refs / f"{bid}.json"
        if not target.exists():
            tmp = target.with_suffix(".tmp")
            tmp.write_text(dumps(ref), encoding="utf-8", newline="\n")
            os.replace(tmp, target)
    for bid in replay.bundles:
        if bid not in bundle_paths:     # trained today: the job exported it under <out>/bundles/<id>
            bundle_paths[bid] = _rel(Path(out) / "bundles" / bid)
    state = {"day": str(pd.Timestamp(day).date()),
             "champion": replay.champion.bundle_id,
             "challengers": {name: {"bundle_id": b.bundle_id, "since": str(pd.Timestamp(since))}
                             for name, (b, since) in sorted(replay.challengers.items())},
             "bundles": dict(sorted(bundle_paths.items()))}
    tmp = Path(out) / (STATE_FILE + ".tmp")
    tmp.write_text(json.dumps(state, indent=1) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, Path(out) / STATE_FILE)


def load_state(out: Path) -> dict | None:
    p = Path(out) / STATE_FILE
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def restore(replay, state: dict, champion_id: str, load_bundle, f_reference: dict, out: Path) -> dict:
    """Put yesterday's champion, challengers, bundles and references into a new Replay."""
    paths = dict(state["bundles"])
    bundles = {bid: (replay.champion if bid == champion_id else load_bundle(_abs(p))) for bid, p in paths.items()}
    for bid, b in bundles.items():
        if b.bundle_id != bid:
            raise StateError(f"bundle at {paths[bid]} is {b.bundle_id[:12]}, state says {bid[:12]}")
    refs = {}
    for bid in bundles:
        if bid == champion_id:
            refs[bid] = f_reference
        else:
            p = Path(out) / "references" / f"{bid}.json"
            if p.exists():
                refs[bid] = json.loads(p.read_text(encoding="utf-8"))
    replay.bundles.update(bundles)
    replay.references.update(refs)
    replay.champion = bundles[state["champion"]]
    replay.challengers = {name: (bundles[c["bundle_id"]], pd.Timestamp(c["since"]))
                          for name, c in state["challengers"].items()}
    return paths


# ----------------------------------------------------------------------- run-day
def day_jobs(jobs: list, day) -> list:
    day = pd.Timestamp(day).normalize()
    return [j for j in jobs if day <= pd.Timestamp(j[0]) < day + pd.Timedelta(days=1)]


def day_config(cfg, day):
    """The run's Config with the window ending at the end of D; S4 only on the last day."""
    day = pd.Timestamp(day).normalize()
    last = pd.Timestamp(cfg.end).normalize()
    end = day + pd.Timedelta(days=1, seconds=-1)
    expected = cfg.expected_champion_alerts if day == last else None
    return cfg.with_window(cfg.start, end, expected_champion_alerts=expected, run=cfg.run,
                           decision_dates=cfg.decision_dates, equality_days=cfg.equality_days)


def check_order(store, cfg, day) -> str:
    """'run' or 'done' (no-op); OrderError when D is not the next day."""
    day = pd.Timestamp(day).normalize()
    first, last_day = pd.Timestamp(cfg.start).normalize(), pd.Timestamp(cfg.end).normalize()
    if not first <= day <= last_day:
        raise OrderError(f"{day.date()} is outside the run {first.date()}..{last_day.date()}")
    last = store.get_state("last_finished_day")
    if last is None:
        if day != first:
            raise OrderError(f"the store is empty: the first day is {first.date()}, not {day.date()}")
        return "run"
    last = pd.Timestamp(last)
    if day <= last:
        return "done"
    if day != last + pd.Timedelta(days=1):
        raise OrderError(f"last finished day is {last.date()}; {day.date()} is not the next day")
    return "run"


def run_day(*, cfg, frame, champion, f_reference, out: Path, day, jobs: list, snapshot=None,
            load_bundle=None) -> dict:
    """Run day D of the replay in `out` (a fresh process per day keeps only the store and the state).

    frame: the model frame up to the end of D, or a function that loads it (the CLI passes
    one, so no second reference to the full frame stays alive while the engine runs)."""
    from src.replay.engine import Replay
    from src.replay.store import Store

    if load_bundle is None:
        from src.api.bundle import load_bundle
    out = Path(out)
    day = pd.Timestamp(day).normalize()
    store = Store(out / "replay.duckdb")
    try:
        status = check_order(store, cfg, day)
        last = store.get_state("last_finished_day")
        state = load_state(out)
        if last is None and state is not None:
            raise StateError(f"{STATE_FILE} exists but the store is empty")
        if last is not None and (state is None or state["day"] != last):
            raise StateError(f"{STATE_FILE} is for {None if state is None else state['day']}, "
                             f"the store finished {last}: restart the run in a new folder")
        if status == "done":
            return {"date": str(day.date()), "status": "already_done", "last_finished_day": last}
        if callable(frame):    # loaded here, so the engine's copy is the only one kept (peak memory)
            frame = frame()
        r = Replay(cfg=day_config(cfg, day), frame=frame, champion=champion, store=store,
                   references={champion.bundle_id: f_reference}, speed="batch", snapshot=snapshot,
                   jobs=day_jobs(jobs, day))
        del frame              # Replay keeps its own filtered, sorted copy
        paths = {champion.bundle_id: _rel(BUNDLE_DIR)}
        if state is not None:
            paths = restore(r, state, champion.bundle_id, load_bundle, f_reference, out)
        r.run(resume=True)
        if store.get_state("last_finished_day") != str(day.date()):
            raise StateError(f"the engine did not finish {day.date()}")
        save_state(out, r, day, paths)
        rows = store.scores("champion", first_day=day, last_day=day)
        return {"date": str(day.date()), "status": "done", "rows_day": int(len(rows)),
                "champion": r.champion.bundle_id[:12], "challengers": sorted(r.challengers)}
    finally:
        store.close()


def check_day(out: Path, day) -> dict:
    """For the DAG's check_day task: the checkpoint is D and D has champion rows."""
    from src.replay.store import open_read_only
    day = pd.Timestamp(day).normalize()
    if not (Path(out) / "replay.duckdb").exists():
        return {"date": str(day.date()), "last_finished_day": None, "rows_day": 0, "ok": False}
    con = open_read_only(Path(out) / "replay.duckdb")
    try:
        last = con.execute("select value from replay_state where key = 'last_finished_day'").fetchone()
        n = con.execute("select count(*) from scores where role = 'champion' and day = ?", [day.date()]).fetchone()[0]
    finally:
        con.close()
    last = None if last is None else last[0]
    state = load_state(out)
    ok = last is not None and pd.Timestamp(last) >= day and n > 0 and state is not None and state["day"] == last
    return {"date": str(day.date()), "last_finished_day": last, "rows_day": int(n), "ok": bool(ok)}


def _no_git_manifest() -> None:
    """Without git (the Airflow image), a challenger manifest records the commit as unknown.

    retrain.export_bundle calls git for the manifest's export metadata only (the bundle id
    hashes the four model files, not the manifest); a missing git binary would crash it.
    """
    from src.replay import retrain
    retrain._git = lambda *args: "unknown"


def cmd_run_day(args) -> dict:
    from src.api.bundle import load_bundle
    from src.api.history import SnapshotStore
    from src.replay.config import from_prereg
    from src.replay.data import SERVING_DB, model_frame
    from src.replay.shadow import make_jobs

    if args.out in PLAIN_RUN_FOLDERS:
        raise SystemExit(f"--out {args.out} is a plain run's folder")
    t0 = time.time()
    check_prereg()
    if not git_available():
        _no_git_manifest()
    cfg = from_prereg(prereg.load(), args.run)
    day = pd.Timestamp(args.date).normalize()
    out = OUT_ROOT / args.out
    out.mkdir(parents=True, exist_ok=True)
    from src.replay.store import Store
    probe = Store(out / "replay.duckdb")
    try:
        status = check_order(probe, cfg, day)
    finally:
        probe.close()
    if status == "done":    # no data loaded for a finished day
        result = run_day(cfg=cfg, frame=None, champion=None, f_reference=None, out=out, day=day, jobs=[])
    else:
        bundle = load_bundle(BUNDLE_DIR)
        reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
        if reference["meta"]["bundle_id"] != bundle.bundle_id:
            raise SystemExit("PSI reference was built for another bundle")
        def frame():
            return model_frame(until=day + pd.Timedelta(days=1), guard=guard)
        snapshot = None if args.champion_only else SnapshotStore(SERVING_DB)
        try:
            jobs = [] if args.champion_only else make_jobs(cfg, out / "bundles", snapshot)
            result = run_day(cfg=cfg, frame=frame, champion=bundle, f_reference=reference, out=out, day=day,
                             jobs=jobs, snapshot=snapshot)
        finally:
            if snapshot is not None:
                snapshot.close()
    result |= {"run": cfg.run, "out": args.out, "champion_only": bool(args.champion_only),
               "seconds": round(time.time() - t0, 1), "peak_rss_mib": peak_rss_mib()}
    return result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m src.replay.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check-prereg")
    rd = sub.add_parser("run-day")
    rd.add_argument("--run", choices=["primary", "sensitivity"], required=True)
    rd.add_argument("--date", required=True)
    rd.add_argument("--out", required=True, help="folder under data/replay/")
    rd.add_argument("--champion-only", action="store_true", help="F alone, no retraining or decisions (S4)")
    cd = sub.add_parser("check-day")
    cd.add_argument("--date", required=True)
    cd.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    try:
        if args.cmd == "check-prereg":
            result = check_prereg()
        elif args.cmd == "run-day":
            result = cmd_run_day(args)
        else:
            result = check_day(OUT_ROOT / args.out, args.date)
            if not result["ok"]:
                print(json.dumps(result))
                return 3
    except Exception as exc:   # refusals and stop conditions fail fast (exit 2); a crash is re-raised (exit 1)
        if type(exc).__name__ not in FAIL_FAST:
            raise
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}))
        return 2
    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    sys.exit(main())
