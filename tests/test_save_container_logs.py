"""scripts/save_container_logs.py: allow-listed container logs before A10 teardown. Runs in CI.

Positive control first: a planted API key (and its secret part) is in the input in several
forms; it must be found there, and found 0 times in the saved file. No Docker: a fake docker.
"""

import json
import re
import secrets
import types

from tests.conftest import PROJECT_ROOT, load_script

saver = load_script("save_container_logs")
KEY_ID, SECRET = "0a1b2c3d4e5f", secrets.token_urlsafe(32)
KEY = f"fip_{KEY_ID}_{SECRET}"
TS = "2026-12-13T14:20:01.123456789Z"
LINES = [
    f'{TS} {{"event":"request","request_id":"8c6f0d2e-1a2b-4c3d-9e8f-0123456789ab","path":"/ask","status":200,"key_id":"{KEY_ID}","auth":"ok"}}',
    f'{TS} INFO:     Uvicorn running on http://0.0.0.0:8001',                       # non-JSON
    f'{TS} {{"event":"request","question":"what is a CTR?"}}',                       # not allow-listed
    f'{TS} {{"event":"request","error":"{KEY}"}}',                                   # key-shaped, allowed field
    f'{TS} Traceback: Authorization: Bearer {KEY}',                                   # key in a traceback
    f'{TS} {{"event":"request","error":"x{SECRET}"}}',                                # secret part alone
    f'{TS} {{"event":"startup","workers":1}}',
]


def fake_docker(logs: dict[str, list[str]], states: dict[str, str]):
    def run(*args):
        out, code = b"", 0
        if args[:2] == ("compose", "--profile"):
            out = b"abc123main\n"
        elif args[0] == "logs":
            name = args[-1]
            code = 0 if name in logs else 1
            out = "\n".join(logs.get(name, [])).encode()
        elif args[0] == "inspect":
            name = args[-1]
            code = 0 if name in states else 1
            out = states.get(name, "").encode()
        return types.SimpleNamespace(returncode=code, stdout=out, stderr=b"")
    return run


def test_filter_positive_control_and_counts():
    assert any(KEY in line for line in LINES) and any(SECRET in line for line in LINES)   # planted
    kept, counts = saver.filter_lines(LINES)
    assert counts == {"kept": 2, "dropped_non_json": 1, "dropped_not_allow_listed": 1, "dropped_key_shaped": 3}
    assert [k["event"]["event"] for k in kept] == ["request", "startup"]
    assert kept[0]["event"]["key_id"] == KEY_ID and kept[0]["ts"] == TS               # key_id is allowed
    text = json.dumps(kept)
    assert KEY not in text and SECRET not in text and "fip_" not in text and "CTR" not in text


def test_main_writes_both_containers_and_their_state(tmp_path, capsys):
    state = json.dumps({"Status": "exited", "ExitCode": 137, "OOMKilled": True, "StartedAt": "a",
                        "FinishedAt": "b", "Error": f"secret {KEY}", "Pid": 0}) + "|2"
    docker = fake_docker({"abc123main": LINES, "fraud-assistant-i6": LINES[:2]},
                         {"abc123main": state, "fraud-assistant-i6": state})
    out = tmp_path / "logs.jsonl"
    assert saver.main(["--out", str(out), "--container", "fraud-assistant-i6"], docker=docker) == 0
    raw = out.read_text(encoding="utf-8")
    assert KEY not in raw and SECRET not in raw                                       # 0 in the saved file
    rows = [json.loads(line) for line in raw.splitlines()]
    summaries = [r for r in rows if "summary" in r]
    assert [s["container"] for s in summaries] == ["main", "container:fraud-assistant-i6"]
    assert summaries[0]["state"] == {"found": True, "Status": "exited", "ExitCode": 137, "OOMKilled": True,
                                     "StartedAt": "a", "FinishedAt": "b", "RestartCount": 2}   # no Error text
    printed = capsys.readouterr().out
    assert KEY not in printed and SECRET not in printed and "Uvicorn" not in printed


def test_missing_container_is_recorded_not_fatal(tmp_path):
    out = tmp_path / "logs.jsonl"
    assert saver.main(["--out", str(out), "--container", "gone"], docker=fake_docker({}, {})) == 0
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert {"container": "container:gone", "found": False} in rows


def test_a10_teardown_saves_logs_before_removing_containers():
    text = "\n".join(line for line in (PROJECT_ROOT / "scripts" / "a10_run.ps1").read_text(encoding="utf-8").splitlines()
                     if not line.lstrip().startswith("#"))
    tail = text[text.index("} finally {"):]
    save = tail.index('"scripts/save_container_logs.py"')
    assert save < tail.index("docker rm -f $I6Name") and save < tail.index("rm -sf assistant")
    assert re.search(r'"--out" \$logFile .*"--container" \$I6Name', tail)
    assert '$logFile = "data/redteam_llm_runs/' in tail                               # the git-ignored folder
