"""The SQL checker: scoping, comparison rules and the end-to-end script.

The queries used here are fixtures for the checker only (counting rows, reading a
prepared table); none of them is a solution to an exercise.
"""

import duckdb
import numpy as np
import pandas as pd
import pytest

from src.analyst.sqlcheck import compare, read_query, scoped_connection
from tests.conftest import load_script


@pytest.fixture
def tiny_gold(tmp_path):
    path = tmp_path / "gold.duckdb"
    con = duckdb.connect(str(path))
    con.execute("""create table fact_transactions as select * from (values
        ('t1', 'A', timestamp '2020-09-30 23:59:59', 1.5, 0),
        ('t2', 'A', timestamp '2020-10-01 00:00:00', 2.5, 1)) v(trans_num, card_key, trans_ts, amt, is_fraud)""")
    for t in ("dim_card", "dim_merchant", "dim_location", "dim_date"):
        con.execute(f"create table {t} as select 1 as k")
    con.execute("create table prepared as select 'A' as card_key, 2 as n, 0.5 as rate")
    con.close()
    return path


def test_pretest_scope_hides_test_quarter_rows(tiny_gold):
    con = scoped_connection(tiny_gold, "pretest")
    assert con.execute("select count(*) from fact_transactions").fetchone()[0] == 1
    con.close()
    con = scoped_connection(tiny_gold, "all")
    assert con.execute("select count(*) from fact_transactions").fetchone()[0] == 2
    con.close()


def test_gold_is_attached_read_only(tiny_gold):
    con = scoped_connection(tiny_gold, "all")
    with pytest.raises(duckdb.Error):
        con.execute("insert into gold.main.prepared values ('B', 1, 0.1)")
    con.close()


def test_unknown_scope_rejected(tiny_gold):
    with pytest.raises(ValueError):
        scoped_connection(tiny_gold, "test")


def frame():
    return pd.DataFrame({"card_key": ["A", "B"], "n": np.array([2, 3], dtype="int64"),
                         "rate": [0.5, 1 / 3], "ts": pd.to_datetime(["2020-01-01", "2020-01-02"]),
                         "flag": [True, False], "maybe": [1.0, np.nan]})


def test_compare_pass_and_float_tolerance():
    got = frame()
    got["rate"] = got["rate"] * (1 + 1e-12)
    got["n"] = got["n"].astype("int32")  # integer width does not matter
    assert compare(got, frame()).status == "PASS"


@pytest.mark.parametrize("change, message", [
    (lambda d: d.rename(columns={"n": "count"}), "columns"),
    (lambda d: d[["n", "card_key", "rate", "ts", "flag", "maybe"]], "columns"),
    (lambda d: d.iloc[:1], "rows"),
    (lambda d: d.assign(rate=d["rate"] * (1 + 1e-6)), "differ"),
    (lambda d: d.assign(n=d["n"] + 1), "differ"),
    (lambda d: d.iloc[::-1], "differ"),                                  # wrong order
    (lambda d: d.assign(maybe=[1.0, 0.0]), "differ"),                     # NULL vs a value
    (lambda d: d.assign(flag=[1, 0]), "boolean"),
    (lambda d: d.assign(ts=d["ts"] + pd.Timedelta(seconds=1)), "differ"),
    (lambda d: d.assign(card_key=["A", "C"]), "differ"),
])
def test_compare_detects_each_kind_of_difference(change, message):
    r = compare(change(frame()), frame())
    assert r.status == "FAIL" and message in r.detail


def test_read_query_treats_empty_and_comment_only_files_as_not_attempted(tmp_path):
    assert read_query(tmp_path / "missing.sql") is None
    (tmp_path / "empty.sql").write_text("-- my notes\n  ;\n", encoding="utf-8")
    assert read_query(tmp_path / "empty.sql") is None
    (tmp_path / "q.sql").write_text("select 1;\n", encoding="utf-8")
    assert read_query(tmp_path / "q.sql") == "select 1;\n"


def test_script_end_to_end_pass_fail_and_not_attempted(tiny_gold, tmp_path):
    sql_check = load_script("sql_check")
    answers, refs = tmp_path / "answers", tmp_path / "ref"
    (refs / "pretest").mkdir(parents=True)
    answers.mkdir()
    expected = pd.DataFrame({"card_key": ["A"], "n": [2], "rate": [0.5]})
    for ex in ("q01", "q02", "q03"):
        expected.to_parquet(refs / "pretest" / f"{ex}.parquet", index=False)
    (answers / "q01.sql").write_text("select card_key, n, rate from gold.main.prepared", encoding="utf-8")
    (answers / "q02.sql").write_text("select card_key, n + 1 as n, rate from gold.main.prepared", encoding="utf-8")
    results = sql_check.run("pretest", ["q01", "q02", "q03"], gold=tiny_gold, answers=answers,
                            reference_root=refs)
    assert {k: v.status for k, v in results.items()} == {"q01": "PASS", "q02": "FAIL", "q03": "NOT ATTEMPTED"}
    (answers / "q03.sql").write_text("select nonsense from nowhere", encoding="utf-8")
    assert sql_check.run("pretest", ["q03"], gold=tiny_gold, answers=answers,
                         reference_root=refs)["q03"].status == "ERROR"

