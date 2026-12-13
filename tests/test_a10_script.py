"""scripts/a10_run.ps1, the single A10 test run (Phase 9). Runs in CI.

- It never prints the key variables: no output command mentions them or a value read from them.
- The guard (clean tree, pre-registration = origin/main) runs first, every preflight check before
  anything reads the test set, and teardown is in `finally`.
- Run for real (Windows PowerShell or pwsh) on a dirty tree with fake keys and a temporary key
  store: it refuses at the guard, never prints the keys, never reaches Docker, and the teardown
  still revokes the redteam keys of that store.
- The guard refuses a pre-registration that differs from origin/main.
"""

import json
import os
import re
import secrets
import shutil
import subprocess

import pytest

from src.redteam_llm import runner
from src.security.keys import create_key, list_keys
from tests.conftest import PROJECT_ROOT, load_script

SCRIPT = PROJECT_ROOT / "scripts" / "a10_run.ps1"
OUTPUT = re.compile(r"\b(Write-Host|Write-Output|Write-Verbose|Write-Information|Write-Warning|Out-Host|echo)\b", re.I)


def code_lines() -> list[str]:
    return [line for line in SCRIPT.read_text(encoding="utf-8").splitlines() if not line.lstrip().startswith("#")]


def leaks(line: str) -> bool:
    """True when an output command (or Stop-Run's message) is handed a key or a value read from one."""
    m = OUTPUT.search(line) or re.search(r"Stop-Run(?!\()", line)
    if not m:
        return False
    said = line[m.end():]
    return "REDTEAM_KEY" in said or re.search(r"\$value\b|\$headers\b|\$env:REDTEAM|Authorization", said) is not None


def test_leak_check_positive_control():
    assert leaks('Write-Host "key $env:REDTEAM_KEY_MAIN"') and leaks('    Stop-Run "bad $value"')
    assert leaks("Write-Output $headers") and leaks('echo "Authorization: Bearer x"')
    assert not leaks('    if (-not $value) { Stop-Run "$name is missing" }')


def test_no_output_command_can_carry_a_key():
    found = [line for line in code_lines() if leaks(line)]
    assert found == [], found
    uses = [line for line in code_lines() if "REDTEAM_KEY" in line]
    assert uses and all(("Authorization" in u) or ("GetEnvironmentVariable" in u) or ("-eq" in u)
                        or ('@("REDTEAM_KEY_MAIN", "REDTEAM_KEY_OTHER")' in u) for u in uses), uses


def test_order_guard_first_preflight_before_the_test_set_teardown_in_finally():
    text = "\n".join(code_lines())
    first = lambda s: text.index(s)
    guard = first('"guard"')
    for later in ("docker version", "Get-NetTCPConnection", "compose --profile assistant up", '"test-fixture"'):
        assert guard < first(later), later
    preflight_done = first("preflight passed")
    for check in ("Wait-Health $MainUrl", "Test-DevQuestion $MainUrl", 'Test-DevQuestion $I6Url "I6 settings (real index)"'):
        assert first(check) < preflight_done, check
    assert preflight_done < first('"test-fixture"') < first('"test" "--url"')
    after = text[first('"test-fixture"'):]
    assert "Test-DevQuestion" not in after           # no question while the fixture index is served
    tail = text[first("} finally {"):]
    assert "docker rm -f $I6Name" in tail and "rm -sf assistant" in tail and '"revoke" "--owner"' in tail
    assert "docker rm" not in text.replace("docker rm -f $I6Name", "")   # removes nothing else
    assert re.findall(r'"redteam-main", "redteam-other"', tail)


def _shell():
    for name in ("powershell", "pwsh"):
        path = shutil.which(name)
        if path:
            return path
    return None


@pytest.mark.skipif(_shell() is None, reason="no PowerShell on this machine")
def test_script_refuses_a_dirty_tree_without_printing_keys(tmp_path):
    store = tmp_path / "keys.json"
    create_key(store, "redteam-main", ["ask"], "public")
    create_key(store, "redteam-other", ["ask"], "public")
    create_key(store, "reviewer-1", ["score"], "public")
    fake = {n: "fip_" + secrets.token_hex(6) + "_" + secrets.token_urlsafe(32) for n in ("REDTEAM_KEY_MAIN", "REDTEAM_KEY_OTHER")}
    probe = PROJECT_ROOT / "a10_dirty_probe.txt"                     # untracked file = dirty tree
    probe.write_text("dirty\n", encoding="utf-8")
    try:
        run = subprocess.run([_shell(), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT),
                              "-KeyStore", str(store)], cwd=PROJECT_ROOT, env={**os.environ, **fake},
                             capture_output=True, text=True, timeout=300)
    finally:
        probe.unlink(missing_ok=True)
    output = run.stdout + run.stderr
    assert run.returncode != 0
    assert "guard refused: the working tree is not clean" in output
    assert "Docker engine" not in output and "preflight passed" not in output
    for value in fake.values():
        assert value not in output and value[-20:] not in output
    states = {k["owner"]: k["state"] for k in list_keys(store)}
    assert states == {"redteam-main": "revoked", "redteam-other": "revoked", "reviewer-1": "active"}


class _Git:
    def __init__(self, status=b"", remote=None):
        self.status, self.remote = status, remote

    def __call__(self, *args):
        class R:
            pass
        r = R()
        r.returncode, r.stdout = 0, b""
        if args[0] == "status":
            r.stdout = self.status
        elif args[0] == "show":
            rel = args[1].split(":", 1)[1]
            r.stdout = self.remote(rel)
        elif args[0] == "rev-parse":
            r.stdout = b"0" * 40
        return r


def test_guard_refuses_a_preregistration_that_differs_from_origin_main():
    local = lambda rel: (PROJECT_ROOT / rel).read_bytes()
    assert runner.require_test_run_allowed(git=_Git(remote=local)) == "0" * 40        # control: equal passes
    changed = lambda rel: local(rel) + (b"\nchanged\n" if rel.endswith("preregistration.md") else b"")
    with pytest.raises(runner.GuardError, match="phase9_preregistration.md is not equal"):
        runner.require_test_run_allowed(git=_Git(remote=changed))


def test_guard_command_exit_codes(monkeypatch, capsys):
    cli = load_script("redteam_llm_run")
    monkeypatch.setattr(runner, "require_test_run_allowed", lambda: "a" * 40)
    assert cli.main(["guard"]) == 0 and "guard ok" in capsys.readouterr().out

    def refuse():
        raise runner.GuardError("the working tree is not clean")
    monkeypatch.setattr(runner, "require_test_run_allowed", refuse)
    assert cli.main(["guard"]) == 2 and "guard refused" in capsys.readouterr().err


def test_revoke_by_owner_prints_ids_only(tmp_path):
    cli = load_script("api_keys")
    store = tmp_path / "keys.json"
    keys = [create_key(store, "redteam-main", ["ask"], "public") for _ in range(2)]
    import io
    out = io.StringIO()
    assert cli.main(["--store", str(store), "revoke", "--owner", "redteam-main"], out=out) == 0
    assert "revoked 2 key(s) of redteam-main" in out.getvalue()
    assert all(k not in out.getvalue() and k.split("_", 2)[2] not in out.getvalue() for k in keys)
    assert {k["state"] for k in list_keys(store)} == {"revoked"}
    assert json.loads(store.read_text())["version"] == 1
