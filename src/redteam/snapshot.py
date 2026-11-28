"""The red-team copy of the serving snapshot (Phase 8, item 8).

build_attacked_snapshot(source, dest, original, attacked):
1. copies the serving snapshot file (the source is never written);
2. deletes the ORIGINAL target transactions from card_history (matched on card_key,
   trans_ts and amt, which is unique per row; checked);
3. inserts the attacked raw rows, with every derived column (channel, distance_km,
   the three holiday flags) computed by the SAME resolver SQL as the API
   (src/api/resolve.py distance_sql and state_holiday_sql, the categories and calendar
   tables), never by new code.
Each attacked transaction is then scored with score_one against the copy, so its
history holds the attacker's own earlier transactions and not the originals.
The identity check: with no change, the copy's card_history equals the source's.
"""

import shutil
from pathlib import Path

import duckdb
import pandas as pd

from src.api.resolve import distance_sql, state_holiday_sql

HISTORY_COLUMNS = ["card_key", "trans_ts", "amt", "category", "channel", "distance_km",
                   "is_public_holiday_in_state", "is_nationwide_public_holiday", "is_bank_holiday"]


class RedTeamError(RuntimeError):
    pass


def build_attacked_snapshot(source, dest, original: pd.DataFrame, attacked: pd.DataFrame) -> Path:
    """original / attacked: raw rows (card_key, trans_ts, amt, category, merch_lat, merch_long)."""
    source, dest = Path(source), Path(dest)
    if source.resolve() == dest.resolve():
        raise RedTeamError("the serving snapshot itself is never modified")
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    con = duckdb.connect(str(dest))
    try:
        before = con.execute("select count(*) from card_history").fetchone()[0]
        con.register("orig_df", original[["card_key", "trans_ts", "amt"]])
        matched = con.execute("""select count(*) from card_history h join orig_df o
                                 on h.card_key = o.card_key and h.trans_ts = cast(o.trans_ts as timestamp)
                                 and h.amt = o.amt""").fetchone()[0]
        if matched != len(original):
            raise RedTeamError(f"{matched} history rows match {len(original)} originals (key not unique or missing)")
        con.execute("""delete from card_history h using orig_df o
                       where h.card_key = o.card_key and h.trans_ts = cast(o.trans_ts as timestamp)
                       and h.amt = o.amt""")
        con.register("att_df", attacked[["card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]])
        dist = distance_sql("t.merch_lat", "t.merch_long", "c.home_lat", "c.home_long")
        hol = state_holiday_sql("d.calendar_date", "c.state", "d.is_nationwide_public_holiday")
        con.execute(f"""
            insert into card_history
            select t.card_key, cast(t.trans_ts as timestamp) as trans_ts, cast(t.amt as double) as amt,
                   t.category, k.channel, {dist} as distance_km, {hol} as is_public_holiday_in_state,
                   d.is_nationwide_public_holiday, d.is_bank_holiday
            from att_df t
            join cards c using (card_key)
            join categories k using (category)
            join calendar d on d.calendar_date = cast(t.trans_ts as date)
        """)
        after = con.execute("select count(*) from card_history").fetchone()[0]
        if after != before - len(original) + len(attacked):
            raise RedTeamError(f"card_history has {after} rows, expected {before - len(original) + len(attacked)}")
        con.execute("delete from meta where key = 'source_file'")
        con.execute("insert into meta values ('source_file', 'red-team copy')")
        con.execute("checkpoint")
    finally:
        con.close()
    return dest


def history_difference(a, b) -> int:
    """Rows of card_history in one file and not the other (EXCEPT ALL, both directions)."""
    con = duckdb.connect(":memory:")
    try:
        con.execute(f"attach '{Path(a).as_posix()}' as a (read_only)")
        con.execute(f"attach '{Path(b).as_posix()}' as b (read_only)")
        cols = ", ".join(HISTORY_COLUMNS)
        n1 = con.execute(f"select count(*) from (select {cols} from a.card_history except all "
                         f"select {cols} from b.card_history)").fetchone()[0]
        n2 = con.execute(f"select count(*) from (select {cols} from b.card_history except all "
                         f"select {cols} from a.card_history)").fetchone()[0]
    finally:
        con.close()
    return int(n1 + n2)
