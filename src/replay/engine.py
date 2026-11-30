"""The replay engine (Phase 8, item 5): one simulated day after another.

Per day D: scheduled jobs (retraining, promotion decisions) -> the monitoring of D-1 at
00:05 -> D's transactions in time order, scored by the champion (and by a challenger
in shadow, whose alerts never reach the queue; several challengers can shadow at
once, e.g. C1 and C2 in the 30-day sensitivity run, each stored as role challenger-<name>). The alert rule is always the bundle's
frozen threshold (probability_raw >= threshold); capacity is only the FIFO review rate
used by monitoring. Labels are written once with their release time and read only as
of the simulated clock (Store.labels_as_of).

Scoring paths
- batch: build_features over the day's cards' history up to the end of D, one booster
  call (src/replay/scoring.score_batch);
- demo / live: the Phase 6 serving path per transaction (score_one), paced by the clock;
- http: like demo, but through a running API (ApiScorer); when it does not answer the
  engine FAILS OPEN: the row is written `unscored`, and the backlog is scored as soon
  as the service answers again (`scored_late`, with the simulated time it was scored).
After the last day the run stops unless the champion's alert count equals the
expected value (stop condition S4) and every alert equals probability_raw >= threshold.
"""

import json
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from src.api.bundle import Bundle
from src.models.features import FINAL_COLUMNS, build_features
from src.monitoring.daily import monitor_day
from src.replay.clock import SimClock
from src.replay.events import day_events
from src.replay.scoring import score_matrix, score_one

REQUEST_FIELDS = ["card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]
LABEL_COLUMNS = ["is_fraud", "gender"]


class StopCondition(RuntimeError):
    """A Phase 8 stop condition (docs/phase8_design.md §15) was met."""


class ScorerUnavailable(RuntimeError):
    pass


class ApiScorer:
    """POST /score to a running API (no Docker needed: a local uvicorn). Fail-open is the engine's job."""

    def __init__(self, url: str, session=None, timeout: float = 5.0):
        import requests
        self.url = url.rstrip("/") + "/score"
        self.session = session or requests.Session()
        self.timeout = timeout
        self._errors = (requests.RequestException,)

    def __call__(self, txn: dict) -> dict:
        body = {k: (txn[k].isoformat() if k == "trans_ts" else txn[k]) for k in REQUEST_FIELDS}
        try:
            r = self.session.post(self.url, json=body, timeout=self.timeout)
        except self._errors as exc:
            raise ScorerUnavailable(type(exc).__name__) from None
        if r.status_code >= 500:
            raise ScorerUnavailable(f"HTTP {r.status_code}")
        r.raise_for_status()
        b = r.json()
        return {k: b[k] for k in ("raw_score", "probability_raw", "probability_calibrated", "alert")} | {
            "reasons": json.dumps(b["reasons"])}


@dataclass
class Replay:
    cfg: object
    frame: pd.DataFrame                  # model frame + merch coords + is_fraud, history included
    champion: Bundle
    store: object                        # src.replay.store.Store
    references: dict                     # bundle_id -> PSI reference
    speed: str = "batch"
    snapshot: object = None              # SnapshotStore, for demo / live
    api: object = None                   # ApiScorer, for http
    seconds_per_day: float | None = None
    sleep: object = None
    jobs: list = field(default_factory=list)   # (timestamp, name, fn(replay, now))
    challengers: dict = field(default_factory=dict)   # name -> (Bundle, since); several may shadow at once
    pending: list = field(default_factory=list)

    def __post_init__(self):
        cfg = self.cfg
        if self.champion.bundle_id != cfg.champion_bundle_id or self.champion.threshold != cfg.champion_threshold:
            raise StopCondition("champion bundle or threshold differs from the pre-registration")
        self.start = pd.Timestamp(cfg.start)
        self.end = pd.Timestamp(cfg.end)
        f = self.frame.copy()
        f["trans_ts"] = pd.to_datetime(f["trans_ts"])
        f = f[f["trans_ts"] <= self.end].sort_values(["card_key", "trans_ts", "trans_num"], kind="stable")
        self.frame = f.reset_index(drop=True)
        self._by_card = {k: v for k, v in self.frame.groupby("card_key", sort=False).indices.items()}
        self.day_of = self.frame["trans_ts"].dt.normalize()
        mode = "http" if self.api is not None else self.speed
        if mode in ("demo", "live") and self.snapshot is None:
            raise ValueError("demo / live speed needs the serving snapshot")
        self.mode = mode
        kwargs = {} if self.sleep is None else {"sleep": self.sleep}
        self.bundles = {self.champion.bundle_id: self.champion}
        self.clock = SimClock(self.start, "batch" if mode == "batch" else self.speed,
                              self.seconds_per_day, **kwargs)

    # ------------------------------------------------------------------ run
    def run(self, resume: bool = True) -> None:
        store, cfg = self.store, self.cfg
        window = self.frame[(self.frame["trans_ts"] >= self.start)]
        store.write_labels(window, cfg.label_delay)          # idempotent (insert or replace)
        if store.get_state("champion_registered") is None:
            store.register_model(self.champion.bundle_id, "champion", self.start, "pre-registered champion")
            store.set_state("champion_registered", "yes")
        last = store.get_state("last_finished_day") if resume else None
        first_day = self.start.normalize() if last is None else pd.Timestamp(last) + pd.Timedelta(days=1)
        if last is not None:
            done = [name for ts, name, _ in self.jobs if pd.Timestamp(ts) < first_day]
            if done:   # a challenger trained before the stop lives in memory only
                raise StopCondition(f"cannot resume after scheduled jobs {done}; rerun with --no-resume")
            self.clock.now = first_day
        for day in pd.date_range(first_day, self.end.normalize(), freq="D"):
            store.delete_day(day)                     # a day stopped half-way starts again
            self.run_day(day)
            store.set_state("last_finished_day", str(day.date()))
        self.monitor(self.end.normalize(), self.end.normalize() + pd.Timedelta(days=1, minutes=5))
        self.check_champion_alerts()

    def run_day(self, day) -> None:
        rows = self.frame[(self.day_of == day) & (self.frame["trans_ts"] >= self.start)]
        rows = rows.sort_values(["trans_ts", "trans_num"], kind="stable")
        monitor_previous = day > self.start.normalize()
        # Batch scores are computed lazily, with the models in place when the transaction
        # arrives: a job at 00:00 (retraining, promotion) applies to that same day, and a job
        # later in the day triggers a new batch for the rest of it (fixed in round 2: the
        # day's batch used to be computed before the day's jobs ran).
        batch_scores, batch_roles = None, None
        out = []
        for ev in day_events(day, rows, self.jobs, monitor_previous):
            self.clock.advance_to(max(ev.ts, self.clock.now))
            if ev.kind == "job":
                ev.payload(self, ev.ts)
            elif ev.kind == "monitoring":
                self.monitor(ev.payload, ev.ts)
            else:
                out.extend(self.drain_pending())
                if self.mode == "batch":
                    roles = [(name, b.bundle_id) for name, b in self._roles()]
                    if roles != batch_roles:
                        batch_scores, batch_roles = {}, roles
                        for r in self.score_day_batch(day, rows):
                            batch_scores.setdefault(r["trans_num"], []).append(r)
                    out.extend(batch_scores.get(rows.loc[ev.payload, "trans_num"], []))
                else:
                    out.extend(self.score_now(rows.loc[ev.payload]))
        out.extend(self.drain_pending())
        self.store.write_scores(pd.DataFrame(out))

    # ------------------------------------------------------------- scoring
    def _roles(self):
        return [("champion", self.champion)] + [(f"challenger-{name}", b)
                                                for name, (b, _) in sorted(self.challengers.items())]

    def score_day_batch(self, day, rows: pd.DataFrame) -> list[dict]:
        if rows.empty:
            return []
        end = day + pd.Timedelta(days=1)
        idx = np.concatenate([self._by_card[c] for c in rows["card_key"].unique()])
        hist = self.frame.loc[np.sort(idx)]
        hist = hist[hist["trans_ts"] < end].drop(columns=[c for c in LABEL_COLUMNS if c in hist.columns])
        feats = build_features(hist)
        X = feats.loc[rows.index, FINAL_COLUMNS]
        out = []
        for role, bundle in self._roles():
            out.extend(self._rows(rows, score_matrix(bundle, X), X, role, bundle))
        return out

    def score_now(self, txn: pd.Series) -> list[dict]:
        req = {k: txn[k] for k in REQUEST_FIELDS}
        req["trans_ts"] = pd.Timestamp(req["trans_ts"]).to_pydatetime()
        out = []
        for role, bundle in self._roles():
            if self.mode == "http" and role == "champion":
                try:
                    res, X = self.api(req), None
                except ScorerUnavailable:
                    self.pending.append(txn)
                    out.append(self._unscored(txn))
                    continue
            else:
                res, X = score_one(bundle, self.snapshot, **req)
            out.append(self._one(txn, res, X, role, bundle, "scored", txn["trans_ts"]))
        return out

    def drain_pending(self) -> list[dict]:
        """Fail-open backlog: score transactions that arrived while the service was down."""
        out = []
        while self.pending:
            txn = self.pending[0]
            req = {k: txn[k] for k in REQUEST_FIELDS}
            req["trans_ts"] = pd.Timestamp(req["trans_ts"]).to_pydatetime()
            try:
                res = self.api(req)
            except ScorerUnavailable:
                break
            self.pending.pop(0)
            out.append(self._one(txn, res, None, "champion", self.champion, "scored_late", self.clock.now))
        return out

    def _base(self, txn, role, bundle, status, scored_at) -> dict:
        return {"trans_num": txn["trans_num"], "card_key": txn["card_key"], "trans_ts": txn["trans_ts"],
                "day": pd.Timestamp(txn["trans_ts"]).normalize(), "role": role, "bundle_id": bundle.bundle_id,
                "status": status, "scored_at": pd.Timestamp(scored_at)}

    def _one(self, txn, res, X, role, bundle, status, scored_at) -> dict:
        row = self._base(txn, role, bundle, status, scored_at) | res
        if X is not None:
            row |= {c: X.iloc[0][c] for c in FINAL_COLUMNS}
        return row

    def _unscored(self, txn) -> dict:
        return self._base(txn, "champion", self.champion, "unscored", self.clock.now)

    def _rows(self, rows, s, X, role, bundle) -> list[dict]:
        """Batch rows as records (scored at their own trans_ts, like the serving path)."""
        df = rows[["trans_num", "card_key", "trans_ts"]].copy()
        df["day"] = df["trans_ts"].dt.normalize()
        df["role"], df["bundle_id"], df["status"] = role, bundle.bundle_id, "scored"
        df["scored_at"] = df["trans_ts"]
        df = df.join(s).join(X)
        return df.to_dict("records")

    # ---------------------------------------------------------- monitoring
    def monitor(self, day, as_of) -> None:
        if self.champion.bundle_id not in self.references:
            raise StopCondition(f"no PSI reference for champion {self.champion.bundle_id[:12]}")
        metrics, alarm_rows = monitor_day(self.store, day, self.references, self.cfg, self.start)
        self.store.write_monitoring(day, as_of, metrics, alarm_rows)

    def check_champion_alerts(self) -> None:
        s = self.store.scores("champion")
        s = s[s["status"] != "unscored"]
        thr = s["bundle_id"].map({k: b.threshold for k, b in self.bundles.items()})
        if thr.isna().any() or not (s["alert"] == (s["probability_raw"] >= thr)).all():
            raise StopCondition("an alert differs from probability_raw >= threshold")
        # S4 is about model F's quarter: the count applies to the pre-registered champion's
        # rows only, so a promotion later in the run does not stop it (the champion-only
        # replay checks the full 969)
        exp = self.cfg.expected_champion_alerts
        f_rows = s[s["bundle_id"] == self.cfg.champion_bundle_id]
        promoted = len(f_rows) < len(s)
        if exp is not None and not promoted and int(f_rows["alert"].sum()) != exp:
            raise StopCondition(f"champion alerts {int(f_rows['alert'].sum())} != expected {exp} (S4)")
