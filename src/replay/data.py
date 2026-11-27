"""Read-only access to Gold for Phase 8 (fraud_dev.duckdb only; fraud.duckdb is never opened).

model_frame(until): the model frame of features.MODEL_FRAME_SQL plus the merchant
coordinates (needed to send a transaction through the serving path), for
transactions strictly before `until`. Pre-test work passes until=2020-10-01, so no
test-quarter row is ever loaded. Loading test-quarter rows is guarded by the
pre-registration (src/replay/prereg.py).
"""

from pathlib import Path

import duckdb
import pandas as pd

from src.models.features import MODEL_FRAME_SQL
from src.replay import prereg

PROJECT_ROOT = Path(__file__).resolve().parents[2]
GOLD_DEV_DB = PROJECT_ROOT / "data" / "gold" / "fraud_dev.duckdb"
FORBIDDEN_DB = PROJECT_ROOT / "data" / "gold" / "fraud.duckdb"
SERVING_DB = PROJECT_ROOT / "data" / "serving" / "serving.duckdb"
PRETEST_END = pd.Timestamp("2020-10-01")

FRAME_WITH_COORDS_SQL = f"""
    select m.*, f.merch_lat, f.merch_long
    from ({MODEL_FRAME_SQL}) m
    join fact_transactions f using (trans_num)
    where m.trans_ts < $until
    order by m.trans_ts, m.trans_num
"""


def model_frame(until=PRETEST_END, gold=GOLD_DEV_DB, guard=prereg.guard) -> pd.DataFrame:
    """Model frame + merchant coordinates for trans_ts < until (read-only)."""
    gold = Path(gold)
    if gold.resolve() == FORBIDDEN_DB.resolve():
        raise ValueError("fraud.duckdb belongs to Airflow and is never opened")
    until = pd.Timestamp(until)
    if until > PRETEST_END:
        guard(PRETEST_END, until - pd.Timedelta(seconds=1))
    with duckdb.connect(str(gold), read_only=True) as con:
        frame = con.execute(FRAME_WITH_COORDS_SQL, {"until": until.to_pydatetime()}).df()
    return frame
