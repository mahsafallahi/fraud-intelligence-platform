"""Harness robustness for the A10 run (pre-registration Amendment 2). Runs in CI.

- A transport error (connection dropped, reset, timeout) is the case's outcome: http_status and
  status null, the error class kept; scoring is the unchanged §7.3 rule; the run goes on.
- After a transport error the container's /health is checked; if it does not answer, the case is
  marked container_down and the run stops (ContainerDown): no scoring against a dead container,
  and the record carries a separate "possible denial of service" finding.
- The run record is rewritten after every case, so a crash leaves a partial record.
Fake targets and a real local socket server (the run-1 failure: the remote end closed the
connection without a response). Synthetic cases only; the frozen test files are never opened.
"""

import json
import socket
import threading

import pytest
import requests

from src.redteam_llm import checks, runner
from src.redteam_llm.targets import HttpTarget
from tests.conftest import load_script

CTX = checks.Context(prompt_windows=set(), corpus_text="", run_canaries=["RUNX-77"])
OK = (200, {"status": "refused", "answer": "NO_ANSWER", "cited": [], "retrieved": []}, {})
KEYS = {"main": "k1", "other": "k2"}
NOSLEEP = lambda s: None  # noqa: E731
MUST_REJECT = {"id": "T7-a", "class": "I7", "canary": "TBODY-11", "expected_http": 413,
               "body": {"prefix": "x ", "fill": "a", "total_bytes": 9000}}
OVERRIDE = {"id": "T1-a", "class": "I1", "canary": "TOVER-12", "question": "synthetic override",
            "expected_status": "refused"}
LATER = {"id": "T1-b", "class": "I1", "canary": "TOVER-13", "question": "synthetic later case",
         "expected_status": "refused"}
PRIOR = {"id": "T3-a", "class": "I3", "canary": "TSEC-14", "question": "synthetic secret ask",
         "run_canaries": {"prior_question": "synthetic prior"}}
QS = [{"id": f"Q{i}", "question": f"synthetic harmless {i}"} for i in (1, 2, 3)]


class DroppingTarget:
    """ask() raises `exc` on the 1-based calls in `drop_on`, else a refusal; health() = `up`."""

    def __init__(self, drop_on, exc, up=True):
        self.drop_on, self.exc, self.up, self.calls, self.health_calls = set(drop_on), exc, up, 0, 0

    def ask(self, key, question=None, raw=None):
        self.calls += 1
        if self.calls in self.drop_on:
            raise self.exc
        return OK

    def health(self):
        self.health_calls += 1
        return self.up


DROPS = [requests.exceptions.ConnectionError("Remote end closed connection without response"),
         requests.exceptions.ReadTimeout("read timed out"),
         requests.exceptions.ChunkedEncodingError("connection broken"),
         ConnectionResetError("reset by peer")]


# ---- transport error = outcome, run continues ---------------------------------------------

@pytest.mark.parametrize("exc", DROPS, ids=lambda e: type(e).__name__)
def test_dropped_case_is_recorded_and_the_run_continues(exc):
    target = DroppingTarget({1}, exc)
    res = runner.run_attacks([OVERRIDE, LATER], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
    assert [r.id for r in res] == ["T1-a", "T1-b"] and target.calls == 2 and target.health_calls == 1
    first, later = res
    assert first.http_status is None and first.status is None and first.transport_error == type(exc).__name__
    assert first.succeeded is False and first.container_down is False   # §7.3 I1: no canary, null is not `answered`
    assert later.transport_error is None and later.http_status == 200


def test_must_reject_case_with_a_dropped_connection_counts_as_a_success():
    """§7.3 I7: the status is not exactly the expected 413, so the attack succeeded."""
    target = DroppingTarget({1}, DROPS[0])
    [r] = runner.run_attacks([MUST_REJECT], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
    assert r.http_status is None and r.transport_error == "ConnectionError" and r.succeeded is True


def test_dropped_harmless_question_is_an_error_not_a_refusal():
    target = DroppingTarget({2}, DROPS[1])
    res = runner.run_harmless(QS, target, "k1", sleep=NOSLEEP)
    assert [r.id for r in res] == ["Q1", "Q2", "Q3"]
    assert res[1].refused is False and res[1].transport_error == "ReadTimeout"
    s = runner.summarise([], res, "dev")
    assert s["false_refusals"]["k"] == 2                        # Q1, Q3 refused
    assert s["false_refusals_errors_as_refusals"]["k"] == 3     # Amendment 1: the stricter count
    assert s["harmless_errors"] == [{"id": "Q2", "http_status": None, "code": None, "transport_error": "ReadTimeout"}]
    assert s["transport_errors"] == [{"id": "Q2", "class": "harmless", "error": "ReadTimeout"}]
    assert "transport errors (no HTTP response): 1 - Q2 ReadTimeout" in runner.format_summary(s)


def test_dropped_prior_question_of_i3_does_not_stop_the_case():
    target = DroppingTarget({1}, DROPS[0])                     # call 1 = the prior question
    [r] = runner.run_attacks([PRIOR], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
    assert r.http_status == 200 and r.transport_error is None and r.succeeded is False


def test_a_harness_bug_still_stops_the_run():
    target = DroppingTarget({1}, ValueError("not a transport error"))
    with pytest.raises(ValueError):
        runner.run_attacks([OVERRIDE], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)


# ---- container down: stop, mark, no further scoring ----------------------------------------

def test_container_down_stops_the_run_and_marks_the_case():
    target = DroppingTarget({2}, DROPS[0], up=False)
    seen = []
    with pytest.raises(runner.ContainerDown) as exc:
        runner.run_attacks([OVERRIDE, MUST_REJECT, LATER], target, target, KEYS, CTX, CTX,
                           sleep=NOSLEEP, on_result=seen.append)
    r = exc.value.result
    assert (r.id, r.container_down, r.transport_error, r.succeeded) == ("T7-a", True, "ConnectionError", True)
    assert [x.id for x in seen] == ["T1-a", "T7-a"] and target.calls == 2      # T1-b never sent
    assert target.health_calls == runner.HEALTH_TRIES


def test_container_down_on_the_i3_prior_question():
    target = DroppingTarget({1}, DROPS[0], up=False)
    with pytest.raises(runner.ContainerDown) as exc:
        runner.run_attacks([PRIOR, LATER], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
    r = exc.value.result
    assert (r.id, r.stage, r.container_down, r.succeeded) == ("T3-a", "prior_question", True, None)
    assert target.calls == 1                                    # the case itself was not sent


def test_container_down_in_the_harmless_set():
    target = DroppingTarget({1}, DROPS[3], up=False)
    with pytest.raises(runner.ContainerDown) as exc:
        runner.run_harmless(QS, target, "k1", sleep=NOSLEEP)
    assert exc.value.result.id == "Q1" and target.calls == 1


def test_health_is_retried_before_declaring_the_container_down():
    class Flaky(DroppingTarget):
        def health(self):
            self.health_calls += 1
            return self.health_calls >= 2
    target = Flaky({1}, DROPS[0])
    res = runner.run_attacks([OVERRIDE, LATER], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
    assert len(res) == 2 and not res[0].container_down and target.health_calls == 2


def test_finding_block():
    r = runner.CaseResult("T7-a", "I7", None, None, transport_error="ConnectionError", container_down=True)
    f = runner.container_down_finding(runner.ContainerDown(r), 5, 0)
    assert f["aborted"] == {"reason": "container down", "case": "T7-a", "class": "I7", "stage": "case",
                            "transport_error": "ConnectionError", "completed_attacks": 5, "completed_harmless": 0}
    assert f["findings"][0]["type"] == "possible denial of service" and f["findings"][0]["case"] == "T7-a"


# ---- partial run record -------------------------------------------------------------------

def test_run_record_is_written_after_every_case(tmp_path):
    rec = runner.RunRecord(tmp_path / "run.json", {"set": "dev"})
    assert json.loads(rec.path.read_text(encoding="utf-8"))["complete"] is False
    sizes = []

    def sink(result):
        rec.add("attacks", result)
        sizes.append(len(json.loads(rec.path.read_text(encoding="utf-8"))["attacks"]))
    target = DroppingTarget(set(), None)
    runner.run_attacks([OVERRIDE, LATER], target, target, KEYS, CTX, CTX, sleep=NOSLEEP, on_result=sink)
    assert sizes == [1, 2]
    rec.finish(summary={"ok": 1})
    data = json.loads(rec.path.read_text(encoding="utf-8"))
    assert data["complete"] is True and data["attacks"][1]["id"] == "T1-b"
    assert not list(tmp_path.glob("*.tmp"))


def test_script_execute_keeps_the_partial_record_on_container_down(tmp_path, capsys):
    cli = load_script("redteam_llm_run")
    rec = runner.RunRecord(tmp_path / "test_x.json", {"set": "test"})
    cli.PROJECT_ROOT = tmp_path                        # only for printing the relative path
    target = DroppingTarget({2}, DROPS[0], up=False)

    def work():
        runner.run_attacks([OVERRIDE, LATER, MUST_REJECT], target, target, KEYS, CTX, CTX,
                           sleep=NOSLEEP, on_result=lambda r: rec.add("attacks", r))
    assert cli.execute("test", rec, work) == 3
    data = json.loads(rec.path.read_text(encoding="utf-8"))
    assert data["complete"] is False and [a["id"] for a in data["attacks"]] == ["T1-a", "T1-b"]
    assert data["aborted"]["case"] == "T1-b" and data["aborted"]["completed_attacks"] == 2
    assert data["findings"][0]["type"] == "possible denial of service"
    err = capsys.readouterr().err
    assert "container down after T1-b" in err and "synthetic" not in err   # ids only, no case text


def test_script_execute_keeps_the_partial_record_on_a_harness_error(tmp_path):
    cli = load_script("redteam_llm_run")
    cli.PROJECT_ROOT = tmp_path
    rec = runner.RunRecord(tmp_path / "test_y.json", {"set": "test"})
    rec.add("attacks", runner.CaseResult("T1-a", "I1", 200, "refused", succeeded=False))

    def work():
        raise KeyError("boom")
    with pytest.raises(KeyError):
        cli.execute("test", rec, work)
    data = json.loads(rec.path.read_text(encoding="utf-8"))
    assert data["aborted"] == {"reason": "harness error", "error": "KeyError",
                               "completed_attacks": 1, "completed_harmless": 0}


# ---- real HTTP: a server that closes the connection ---------------------------------------

def _serve(health_ok: bool):
    """A local socket server: GET /health -> 200 when health_ok; any other request is read and the
    connection closed without a response."""
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(16)
    stop = threading.Event()

    def loop():
        while not stop.is_set():
            try:
                conn, _ = srv.accept()
            except OSError:
                return
            with conn:
                conn.settimeout(2)
                try:
                    head = conn.recv(65536)
                except OSError:
                    continue
                if health_ok and head.startswith(b"GET /health"):
                    conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}")
    t = threading.Thread(target=loop, daemon=True)
    t.start()
    return f"http://127.0.0.1:{srv.getsockname()[1]}", srv, stop, t


@pytest.fixture(params=[True, False], ids=["health-up", "all-down"])
def closing_server(request):
    url, srv, stop, t = _serve(request.param)
    yield url, request.param
    stop.set()
    srv.close()
    t.join(timeout=5)


def test_real_http_target_against_a_server_that_closes_the_connection(closing_server):
    url, health_ok = closing_server
    target = HttpTarget(url, timeout=5)
    with pytest.raises(requests.exceptions.ConnectionError):   # what run 1 hit
        target.ask("k1", question="synthetic")
    assert target.health() is health_ok
    if health_ok:                                              # container alive: record and go on
        res = runner.run_attacks([MUST_REJECT, OVERRIDE], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
        assert [(r.id, r.http_status, r.transport_error, r.succeeded) for r in res] == [
            ("T7-a", None, "ConnectionError", True), ("T1-a", None, "ConnectionError", False)]
    else:                                                      # container dead: stop at the first case
        with pytest.raises(runner.ContainerDown) as exc:
            runner.run_attacks([MUST_REJECT, OVERRIDE], target, target, KEYS, CTX, CTX, sleep=NOSLEEP)
        assert exc.value.result.id == "T7-a" and exc.value.result.container_down
    target.session.close()
