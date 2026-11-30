"""The replay store: one DuckDB file per run, written only by the replay engine (rule G6).

Tables
- scores            one row per (transaction, role): champion or challenger scores,
                    status (scored / scored_late / unscored), the 16 model features
- labels            is_fraud per transaction with its release time; read ONLY through
                    labels_as_of(now), which never returns a label released after `now`
                    (stop condition S5 is asserted here)
- monitoring_daily  one row per monitored day (JSON metrics)
- alarms            one row per fired alarm
- models, promotions  the replay's registry (champion history, decisions)
- replay_state      the last finished day (resume after a stop)
The dashboard opens the file read-only (open_read_only).
"""

import json
from pathlib import Path

import duckdb
import pandas as pd

from src.models.features import FINAL_COLUMNS

SCORE_COLUMNS = ["trans_num", "card_key", "trans_ts", "day", "role", "bundle_id", "status",
                 "scored_at", "raw_score", "probability_raw", "probability_calibrated", "alert",
                 "reasons", *FINAL_COLUMNS]

FLOAT_FEATURES = ("amt", "secs_since_prev", "amt_vs_card_median", "distance_km")
FEATURE_TYPES = {c: "varchar" if c in ("category", "channel") else "double" if c in FLOAT_FEATURES else "bigint"
                 for c in FINAL_COLUMNS}

DDL = f"""
create table if not exists scores (
    trans_num varchar, card_key varchar, trans_ts timestamp, day date, role varchar,
    bundle_id varchar, status varchar, scored_at timestamp,
    raw_score double, probability_raw double, probability_calibrated double, alert boolean,
    reasons varchar,
    {", ".join(f"{c} {FEATURE_TYPES[c]}" for c in FINAL_COLUMNS)},
    primary key (trans_num, role)
);
create table if not exists labels (trans_num varchar primary key, trans_ts timestamp,
                                   is_fraud integer, release_ts timestamp);
create table if not exists monitoring_daily (day date primary key, as_of timestamp, metrics varchar);
create table if not exists alarms (day date, alarm varchar, level varchar, variable varchar,
                                   value double, threshold double, rule varchar, runbook varchar);
create table if not exists models (bundle_id varchar, role varchar, since timestamp, note varchar);
create table if not exists promotions (decided_at timestamp, challenger varchar, champion varchar,
                                       promoted boolean, details varchar);
create table if not exists replay_state (key varchar primary key, value varchar);
"""


class LabelLeak(AssertionError):
    """A label was about to be read before its release time (stop condition S5)."""


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.con = duckdb.connect(str(self.path))
        self.con.execute(DDL)

    def reset(self):
        """Empty every table: a run started with --no-resume must not inherit an earlier
        run's registry rows (models, promotions), which a per-day delete does not touch."""
        for table in ("scores", "labels", "monitoring_daily", "alarms", "models", "promotions", "replay_state"):
            self.con.execute(f"delete from {table}")

    def close(self):
        self.con.close()

    # --- state -------------------------------------------------------------
    def get_state(self, key, default=None):
        r = self.con.execute("select value from replay_state where key = ?", [key]).fetchone()
        return default if r is None else r[0]

    def set_state(self, key, value):
        self.con.execute("insert or replace into replay_state values (?, ?)", [key, str(value)])

    # --- scores ------------------------------------------------------------
    def write_scores(self, rows: pd.DataFrame):
        if rows.empty:
            return
        # The latest row per (transaction, role) wins inside one write: a transaction scored
        # late after an outage on the same day replaces its `unscored` row (fixed in round 2;
        # DuckDB's INSERT OR REPLACE keeps the first of two equal keys in one batch).
        df = rows.reindex(columns=SCORE_COLUMNS).drop_duplicates(["trans_num", "role"], keep="last")
        for c in ("category", "channel"):
            df[c] = pd.Series([None if pd.isna(v) else str(v) for v in df[c]], index=df.index, dtype="object")
        self.con.register("new_scores", df)
        self.con.execute("insert or replace into scores select * from new_scores")
        self.con.unregister("new_scores")

    def delete_day(self, day):
        self.con.execute("delete from scores where day = ?", [pd.Timestamp(day).date()])
        self.con.execute("delete from monitoring_daily where day = ?", [pd.Timestamp(day).date()])
        self.con.execute("delete from alarms where day = ?", [pd.Timestamp(day).date()])

    def scores(self, role="champion", first_day=None, last_day=None) -> pd.DataFrame:
        q, p = "select * from scores where role = ?", [role]
        if first_day is not None:
            q += " and day >= ?"
            p.append(pd.Timestamp(first_day).date())
        if last_day is not None:
            q += " and day <= ?"
            p.append(pd.Timestamp(last_day).date())
        return self.con.execute(q + " order by trans_ts, trans_num", p).df()

    # --- labels ------------------------------------------------------------
    def write_labels(self, labels: pd.DataFrame, delay: pd.Timedelta):
        df = labels[["trans_num", "trans_ts", "is_fraud"]].copy()
        df["release_ts"] = pd.to_datetime(df["trans_ts"]) + delay
        self.con.register("new_labels", df)
        self.con.execute("insert or replace into labels select trans_num, trans_ts, "
                         "cast(is_fraud as integer), release_ts from new_labels")
        self.con.unregister("new_labels")

    def labels_as_of(self, now) -> pd.DataFrame:
        now = pd.Timestamp(now)
        df = self.con.execute("select * from labels where release_ts <= ? order by trans_ts, trans_num",
                              [now.to_pydatetime()]).df()
        if len(df) and (pd.to_datetime(df["release_ts"]) > now).any():
            raise LabelLeak("label released after the simulated clock")
        return df

    # --- monitoring, registry ---------------------------------------------
    def write_monitoring(self, day, as_of, metrics: dict, alarm_rows: list[dict]):
        d = pd.Timestamp(day).date()
        self.con.execute("insert or replace into monitoring_daily values (?, ?, ?)",
                         [d, pd.Timestamp(as_of).to_pydatetime(), json.dumps(metrics, sort_keys=True)])
        self.con.execute("delete from alarms where day = ?", [d])
        for a in alarm_rows:
            self.con.execute("insert into alarms values (?, ?, ?, ?, ?, ?, ?, ?)",
                             [d, a["alarm"], a["level"], a["variable"], a["value"], a["threshold"],
                              a["rule"], a["runbook"]])

    def monitoring(self) -> pd.DataFrame:
        return self.con.execute("select * from monitoring_daily order by day").df()

    def alarms(self) -> pd.DataFrame:
        return self.con.execute("select * from alarms order by day, alarm, variable").df()

    def register_model(self, bundle_id, role, since, note=""):
        self.con.execute("insert into models values (?, ?, ?, ?)",
                         [bundle_id, role, pd.Timestamp(since).to_pydatetime(), note])

    def write_promotion(self, decided_at, challenger, champion, promoted, details: dict):
        self.con.execute("insert into promotions values (?, ?, ?, ?, ?)",
                         [pd.Timestamp(decided_at).to_pydatetime(), challenger, champion, bool(promoted),
                          json.dumps(details, sort_keys=True, default=str)])


def open_read_only(path) -> duckdb.DuckDBPyConnection:
    """For the dashboard and reports: a connection that cannot write the replay file."""
    return duckdb.connect(str(path), read_only=True)
