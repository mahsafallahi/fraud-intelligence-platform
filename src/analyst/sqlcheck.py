"""The SQL exercise checker (Phase 8, item 1): scoped Gold access and result comparison.

- scoped_connection(): an in-memory DuckDB that attaches the Gold dev file READ-ONLY
  and exposes the five mart tables under their plain names, with fact_transactions
  filtered to the scope. The owner's query runs unchanged in every scope.
- compare(): the owner's result vs the stored pandas reference. Same column names in
  the same order; rows in the spec's order; integers, strings, booleans, dates and
  timestamps exact; floats with relative tolerance 1e-9; NULL must match NULL.

This module contains no exercise solution; it only runs and compares.
"""

from dataclasses import dataclass
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

MART_TABLES = ("fact_transactions", "dim_card", "dim_merchant", "dim_location", "dim_date")
SCOPES = {"pretest": "2020-10-01", "all": None}
REL_TOL = 1e-9
ABS_TOL = 1e-12
EXERCISES = ("q01", "q02", "q03", "q04", "q05", "q06", "q06b", "q07", "q08")


def scope_filter(scope: str) -> str:
    if scope not in SCOPES:
        raise ValueError(f"unknown scope {scope!r}; expected one of {sorted(SCOPES)}")
    cutoff = SCOPES[scope]
    return "" if cutoff is None else f" where trans_ts < timestamp '{cutoff} 00:00:00'"


def scoped_connection(gold_path, scope: str) -> duckdb.DuckDBPyConnection:
    """In-memory connection with the mart tables as views; Gold is attached read-only."""
    gold_path = Path(gold_path)
    if not gold_path.is_file():
        raise FileNotFoundError(gold_path)
    where = scope_filter(scope)
    con = duckdb.connect(":memory:")
    con.execute(f"attach '{gold_path.as_posix()}' as gold (read_only)")
    for t in MART_TABLES:
        con.execute(f"create view {t} as select * from gold.main.{t}"
                    + (where if t == "fact_transactions" else ""))
    return con


def read_query(path: Path) -> str | None:
    """The query text, or None when the file is missing or holds only whitespace/comments."""
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    body = "\n".join(line for line in text.splitlines() if not line.strip().startswith("--"))
    return text if body.strip().strip(";").strip() else None


@dataclass
class Result:
    status: str          # PASS, FAIL, NOT ATTEMPTED, ERROR
    detail: str = ""


def _kind(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "bool"
    if pd.api.types.is_integer_dtype(s):
        return "int"
    if pd.api.types.is_float_dtype(s):
        return "float"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "datetime"
    return "other"


def _row_text(df: pd.DataFrame, i: int) -> str:
    return ", ".join(f"{c}={df.iloc[i][c]!r}" for c in df.columns)


def compare(got: pd.DataFrame, expected: pd.DataFrame) -> Result:
    """Compare a query result with its reference (both already in the spec's order)."""
    if list(got.columns) != list(expected.columns):
        return Result("FAIL", f"columns {list(got.columns)} != expected {list(expected.columns)}")
    if len(got) != len(expected):
        return Result("FAIL", f"{len(got)} rows, expected {len(expected)}")
    got = got.reset_index(drop=True)
    expected = expected.reset_index(drop=True)
    bad = np.zeros(len(got), dtype=bool)
    for c in expected.columns:
        g, e = got[c], expected[c]
        g_null, e_null = g.isna().to_numpy(), e.isna().to_numpy()
        col_bad = g_null != e_null
        both = ~g_null & ~e_null
        ke, kg = _kind(e), _kind(g)
        if ke in ("float", "int"):
            if kg not in ("float", "int"):
                return Result("FAIL", f"column {c}: type {g.dtype}, expected a number")
            gv = g.to_numpy(dtype="float64", na_value=np.nan)
            ev = e.to_numpy(dtype="float64", na_value=np.nan)
            # integers exact (a count returned as a whole-number double is accepted), floats with tolerance
            ok = (gv == ev) if ke == "int" else np.isclose(gv, ev, rtol=REL_TOL, atol=ABS_TOL)
        elif ke == "datetime":
            if kg != "datetime":
                return Result("FAIL", f"column {c}: type {g.dtype}, expected a timestamp")
            ok = (pd.to_datetime(g).astype("datetime64[us]").to_numpy()
                  == pd.to_datetime(e).astype("datetime64[us]").to_numpy())
        elif ke == "bool":
            if kg != "bool":
                return Result("FAIL", f"column {c}: type {g.dtype}, expected a boolean")
            ok = g.to_numpy(dtype=object, na_value=None) == e.to_numpy(dtype=object, na_value=None)
        else:
            ok = g.astype(str).to_numpy() == e.astype(str).to_numpy()
        col_bad |= both & ~np.asarray(ok, dtype=bool)
        bad |= col_bad
    if bad.any():
        i = int(np.flatnonzero(bad)[0])
        return Result("FAIL", f"{int(bad.sum())} rows differ; first at row {i}:\n"
                              f"  got:      {_row_text(got, i)}\n  expected: {_row_text(expected, i)}")
    return Result("PASS", f"{len(got)} rows")


def check_one(con, query: str | None, expected: pd.DataFrame) -> Result:
    if query is None:
        return Result("NOT ATTEMPTED")
    try:
        got = con.execute(query).df()
    except duckdb.Error as exc:
        return Result("ERROR", f"{type(exc).__name__}: {exc}")
    return compare(got, expected)
