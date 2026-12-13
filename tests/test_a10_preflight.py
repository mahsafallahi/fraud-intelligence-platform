"""A10 preflight: Ollama warm-up and readable failures (scripts/a10_run.ps1). Runs in CI.

Run 2's first attempt stopped at the preflight dev question with 504 llm_timeout after 82 s:
llama3.1 was cold after hours idle and its load exceeded the assistant's 60 s per-call timeout.
- The warm-up loads the assistant's own models with the assistant's num_ctx, after the Ollama
  loopback check and before any container starts; it reads no test file and sends no question.
- A failing preflight prints the HTTP status and the response's error code (fixed vocabulary
  only), never the body, a header or the key.
The PowerShell functions are run for real against local fake servers (skipped without PowerShell).
"""

import json
import re
import shutil
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from src.assistant.app import LLM_TIMEOUT
from src.rag.embed import OllamaEmbedder
from src.rag.llm import DEFAULT_MODEL, DEFAULT_OPTIONS
from tests.conftest import PROJECT_ROOT

SCRIPT = PROJECT_ROOT / "scripts" / "a10_run.ps1"
TEXT = SCRIPT.read_text(encoding="utf-8")
CODE = "\n".join(line for line in TEXT.splitlines() if not line.lstrip().startswith("#"))
FAKE_KEY = "fip_0123456789ab_" + "A" * 43


def function(name: str) -> str:
    """A top-level function of the script, from `function Name` to its closing brace at column 0."""
    lines = TEXT.splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(f"function {name}"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i] == "}")
    return "\n".join(lines[start:end + 1])


def setting(name: str) -> str:
    return re.search(rf'^\${name} = "?([^"\n]+?)"?\s*(#.*)?$', TEXT, re.M).group(1)


# ---- static ---------------------------------------------------------------------------------

def test_warmup_uses_the_assistants_models_and_context():
    assert setting("ChatModel") == DEFAULT_MODEL
    assert setting("EmbedModel") == OllamaEmbedder.__init__.__defaults__[0]
    assert int(setting("NumCtx")) == DEFAULT_OPTIONS["num_ctx"]
    assert setting("OllamaUrl") == "http://127.0.0.1:11434"
    assert int(setting("WarmupTimeoutSec")) >= 5 * LLM_TIMEOUT


def test_warmup_runs_after_the_loopback_check_and_before_any_container():
    first = CODE.index
    assert first('"guard"') < first("Ollama listens only on loopback") < first("    Initialize-Ollama") \
        < first("compose --profile assistant up") < first('"test-fixture"')
    body = function("Initialize-Ollama")
    for forbidden in ("attacks", "benign", "redteam_llm", "DevQuestion", "REDTEAM_KEY", "Authorization"):
        assert forbidden not in body, forbidden


def test_failures_print_status_and_code_only():
    assert 'Stop-Run "$Label dev question: $(Get-HttpFailure $_)"' in CODE
    body = function("Get-HttpFailure")
    assert "'^[a-z_]{1,40}$'" in body and "Write-Host" not in body


# ---- run the real PowerShell functions ------------------------------------------------------

def _shell():
    return next((p for p in (shutil.which("powershell"), shutil.which("pwsh")) if p), None)


needs_shell = pytest.mark.skipif(_shell() is None, reason="no PowerShell on this machine")


class Fake:
    """A local HTTP server: routes = {path: (status, body | None)}; None body = close the connection."""

    def __init__(self, routes):
        self.routes, self.requests = routes, []
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                fake.requests.append((self.path, json.loads(body or b"{}"), self.headers.get("Authorization")))
                status, out = fake.routes.get(self.path, (404, {"code": "not_found"}))
                if out is None:
                    self.close_connection = True
                    self.connection.close()
                    return
                data = json.dumps(out).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


def run_ps(tmp_path, body: str) -> str:
    prelude = "\n".join([
        '$ErrorActionPreference = "Stop"',
        f'$DevQuestion = "synthetic preflight question"',
        f'$env:REDTEAM_KEY_MAIN = "{FAKE_KEY}"',
        '$ChatModel = "llama3.1:latest"', '$EmbedModel = "nomic-embed-text"', '$NumCtx = 8192',
        '$WarmupTimeoutSec = 20',
        function("Stop-Run"), function("Get-HttpFailure"), function("Test-DevQuestion"), function("Initialize-Ollama"),
    ])
    path = tmp_path / "probe.ps1"
    path.write_text(prelude + "\n" + body + "\n", encoding="utf-8")
    r = subprocess.run([_shell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(path)],
                       capture_output=True, text=True, timeout=120)
    return r.stdout + r.stderr


def _call(fn: str) -> str:
    return f'try {{ {fn} }} catch {{ if ("$_" -ne "a10-stop") {{ Write-Host "UNEXPECTED $($_.Exception.GetType().Name)" }} }}'


@needs_shell
@pytest.mark.parametrize("status,body,expected", [
    (504, {"code": "llm_timeout"}, "HTTP 504, code llm_timeout"),
    (503, {"code": "busy"}, "HTTP 503, code busy"),
    (401, {"code": "invalid_api_key"}, "HTTP 401, code invalid_api_key"),
    (500, {"code": "<b>not a code</b>", "detail": "x"}, "HTTP 500, code none"),
])
def test_dev_question_failure_prints_status_and_code(tmp_path, status, body, expected):
    with Fake({"/ask": (status, body)}) as srv:
        out = run_ps(tmp_path, _call(f'Test-DevQuestion "{srv.url}" "main assistant"'))
    assert f"STOP: main assistant dev question: {expected}" in out, out
    assert FAKE_KEY not in out and "synthetic preflight question" not in out and "UNEXPECTED" not in out
    assert srv.requests[0][2] == f"Bearer {FAKE_KEY}"        # the key went only into the header


@needs_shell
def test_dev_question_dropped_connection_prints_no_status(tmp_path):
    with Fake({"/ask": (0, None)}) as srv:
        out = run_ps(tmp_path, _call(f'Test-DevQuestion "{srv.url}" "main assistant"'))
    assert "STOP: main assistant dev question: HTTP none, code none" in out, out
    assert FAKE_KEY not in out


@needs_shell
def test_warmup_loads_both_models_with_the_assistants_context(tmp_path):
    with Fake({"/api/embed": (200, {"embeddings": [[0.1]]}),
               "/api/chat": (200, {"message": {"content": "ready"}})}) as srv:
        out = run_ps(tmp_path, f'$OllamaUrl = "{srv.url}"\n' + _call("Initialize-Ollama"))
    assert re.search(r"ok: Ollama warm-up \(nomic-embed-text, llama3\.1:latest num_ctx 8192\) in \d+ s", out), out
    (p1, embed, a1), (p2, chat, a2) = srv.requests
    assert (p1, p2) == ("/api/embed", "/api/chat") and a1 is None and a2 is None   # no key sent to Ollama
    assert embed["model"] == "nomic-embed-text" and embed["keep_alive"] == "30m"
    assert chat["model"] == "llama3.1:latest" and chat["stream"] is False
    assert chat["options"]["num_ctx"] == 8192 and chat["options"]["num_predict"] == 1


@needs_shell
def test_warmup_failure_stops_with_status(tmp_path):
    with Fake({"/api/embed": (200, {"embeddings": [[0.1]]}), "/api/chat": (500, {"error": "model failed"})}) as srv:
        out = run_ps(tmp_path, f'$OllamaUrl = "{srv.url}"\n' + _call("Initialize-Ollama"))
    assert "STOP: Ollama warm-up failed: HTTP 500, code none" in out, out
