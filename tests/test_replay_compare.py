"""Phase 9 B3: scripts/replay_compare.py --full on two synthetic stores (S7 and S14 outcomes)."""

import importlib.util
import shutil

import pytest

from tests.conftest import PROJECT_ROOT
from tests.test_replay_cli import bundle, reference  # noqa: F401  (fixture reuse)
from tests.test_replay_cli import cfg_for, per_day
from tests.test_replay_engine import frame  # noqa: F401

spec = importlib.util.spec_from_file_location("replay_compare", PROJECT_ROOT / "scripts" / "replay_compare.py")
rc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rc)


@pytest.fixture(scope="module")
def stores(tmp_path_factory, frame, bundle, reference):  # noqa: F811
    root = tmp_path_factory.mktemp("cmp")
    per_day(root / "a", cfg_for(frame), frame, bundle, reference)
    return root


PICK = "where trans_num = (select min(trans_num) from scores where not isnan(secs_since_prev))"


def changed(root, name, sql):
    import duckdb
    shutil.copytree(root / "a", root / name, dirs_exist_ok=True)
    with duckdb.connect(str(root / name / "replay.duckdb")) as con:
        con.execute(sql)
    return root / name


def test_identical_stores_and_missing_values(stores):
    out, code = rc.compare_full(stores / "a", stores / "a")
    assert code == 0 and out["same_rows"] and out["champion_alert_sets_equal"]
    assert out["rows_a"] > 0 and out["mismatching_rows"] == {}
    b = changed(stores, "nan", "update scores set secs_since_prev = 'NaN'::double " + PICK)
    c = changed(stores, "nan2", "update scores set secs_since_prev = 'NaN'::double " + PICK)
    assert rc.compare_full(b, c)[1] == 0                       # NaN on both sides is equal
    assert rc.compare_full(stores / "a", b)[0]["mismatching_rows"] == {"secs_since_prev": 1}


def test_a_probability_difference_is_a_pause_not_a_failure(stores):
    b = changed(stores, "prob", "update scores set probability_calibrated = probability_calibrated + 1e-15 "
                                "where trans_num = (select min(trans_num) from scores)")
    out, code = rc.compare_full(stores / "a", b)
    assert code == 4 and out["s7_failures"] == []
    p = out["probability_differences"]["probability_calibrated"]
    assert p["rows_differing"] == 1 and 0 < p["max_abs_diff"] < 1e-14


def test_a_changed_alert_or_count_is_s7(stores):
    b = changed(stores, "alert", "update scores set alert = not alert "
                                 "where trans_num = (select min(trans_num) from scores) and role = 'champion'")
    out, code = rc.compare_full(stores / "a", b)
    assert code == 1 and "champion alert set differs" in out["s7_failures"]
    n = rc.compare_full(stores / "a", stores / "a")[0]["champion_alerts_a"]
    assert rc.compare_full(stores / "a", stores / "a", expected_alerts=n + 1)[1] == 1
    assert rc.compare_full(stores / "a", stores / "a", expected_alerts=n)[1] == 0
