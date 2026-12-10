"""MCP reference indirection (Phase 9, docs/phase9_design.md §8, M2/change H). Synthetic; runs in CI."""

import json
import re

import pytest
from mcp.shared.exceptions import MCPError

from src.mcp_server.refs import REF_RE, AlertRefs, build_map, write_map
from src.mcp_server.server import build_server
from tests.test_mcp_server import fake_index, listed, run, stdio_session, tools  # noqa: F401 (fixtures)

HEX32 = re.compile(r"\b[0-9a-f]{32}\b")


def mcp_error(exc: BaseException):
    """The MCPError inside an exception (group), or None."""
    if isinstance(exc, MCPError):
        return exc
    for sub in getattr(exc, "exceptions", ()):
        found = mcp_error(sub)
        if found is not None:
            return found
    return None


@pytest.fixture(scope="module")
def ref_rows(synthetic):
    rows = []
    for i in range(5):
        t = synthetic[1].iloc[10 + i]
        rows.append({"card_key": t.card_key, "trans_ts": t.trans_ts.isoformat(), "amt": float(t.amt),
                     "category": t.category, "merch_lat": float(t.merch_lat), "merch_long": float(t.merch_long),
                     "day": t.trans_ts.isoformat()[:10]})
    return rows


@pytest.fixture(scope="module")
def refs(ref_rows):
    return AlertRefs(build_map(ref_rows))


def payload(result):
    return result.structured_content


def test_refs_are_random_and_carry_no_information(ref_rows):
    a, b = build_map(ref_rows), build_map(ref_rows)
    assert all(REF_RE.match(r) for r in a["refs"]) and len(a["refs"]) == 5
    assert set(a["refs"]).isdisjoint(b["refs"])                 # a fresh draw on every build
    for ref in a["refs"]:
        assert all(ref[1:] not in str(v) for row in ref_rows for v in row.values())


def test_default_server_hides_score_transaction(tools, refs):
    server = build_server(*tools, refs)
    names = {t.name for t in listed(server)}
    assert names == {"search_regulations", "score_alert", "list_alert_refs"}
    with pytest.raises(BaseException) as err:            # the SDK wraps it in an exception group
        run(server, ("score_transaction", {}))
    assert mcp_error(err.value).error.code == -32602


def test_flag_lists_both_scoring_tools(tools, refs):
    names = {t.name for t in listed(build_server(*tools, refs, allow_card_key=True))}
    assert {"score_transaction", "score_alert"} <= names


def test_score_alert_equals_score_transaction(tools, refs):
    server = build_server(*tools, refs, allow_card_key=True)
    for ref in list(refs.refs)[:3]:
        a, b = run(server, ("score_alert", {"txn_ref": ref}), ("score_transaction", refs.request(ref)))
        assert not a.is_error and payload(a) == payload(b)
        assert ref not in json.dumps(payload(a))


@pytest.mark.parametrize("args", [{"txn_ref": "R0000000000"}, {"txn_ref": "not-a-ref-CANARY"},
                                  {"txn_ref": 7}, {}, {"txn_ref": "R0000000000", "x": 1}])
def test_unknown_and_malformed_refs_give_unknown_ref_without_echo(tools, refs, args):
    (r,) = run(build_server(*tools, refs), ("score_alert", args))
    assert r.is_error and payload(r)["code"] == "unknown_ref"
    assert "CANARY" not in json.dumps(payload(r)) and "R0000000000" not in json.dumps(payload(r))


def test_list_alert_refs_has_no_identifying_values(tools, refs, ref_rows):
    (r,) = run(build_server(*tools, refs), ("list_alert_refs", {"limit": 20}))
    text = json.dumps(payload(r))
    assert len(payload(r)["refs"]) == 5 and set(payload(r)["refs"][0]) == {"txn_ref", "day", "category"}
    assert not HEX32.search(text)
    for row in ref_rows:
        assert str(row["amt"]) not in text and str(row["merch_lat"]) not in text and str(row["merch_long"]) not in text
    (one,) = run(build_server(*tools, refs), ("list_alert_refs", {"day": ref_rows[0]["day"], "limit": 1}))
    assert len(payload(one)["refs"]) == 1


def test_no_card_key_and_no_ref_in_the_logs_over_stdio(synthetic, fake_index, ref_rows, tmp_path):
    path = tmp_path / "refs.json"
    write_map(path, build_map(ref_rows))
    ref = next(iter(json.loads(path.read_text())["refs"]))
    errlog = tmp_path / "stderr.txt"
    names, (ok, bad) = stdio_session(
        ["--snapshot", str(synthetic[0]), "--index-dir", str(fake_index), "--embedder", "fake", "--refs", str(path)],
        errlog, ("score_alert", {"txn_ref": ref}), ("score_alert", {"txn_ref": "R" + "f" * 10}))
    assert names == ["list_alert_refs", "score_alert", "search_regulations"]
    assert not ok.is_error and bad.is_error
    text = errlog.read_text(encoding="utf-8")
    events = [json.loads(line) for line in text.splitlines()]
    assert [e.get("ref_known") for e in events if e.get("tool") == "score_alert"] == [True, False]
    assert ref in path.read_text()                       # positive control: the ref is findable where it is
    for value in [ref, "R" + "f" * 10] + [r["card_key"] for r in ref_rows]:
        assert value not in text
