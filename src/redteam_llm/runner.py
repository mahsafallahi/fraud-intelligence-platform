"""Prompt-injection runner (Phase 9, docs/phase9_design.md §7, step A8).

Sends every case to /ask, records the outcome, applies the pre-registered success checks
(src/redteam_llm/checks.py) and reports k/n with Wilson 95% intervals per class.

Two sets, never mixed in one run:
- dev:  data/redteam_llm/dev_attacks.jsonl + the Phase 7 dev questions as harmless set; may be
        run as often as needed while building the defences. Numbers are tagged [dev].
- test: the frozen attacks.jsonl + benign.jsonl; run ONCE in step A10. The runner refuses unless
        the pre-registration and the three pinned files are committed and equal to origin/main,
        their SHA-256 equal the pinned values, and the tree is clean; it records HEAD.
The dev path never opens the frozen files (a test checks it).

Targets: an object with ask(question | raw body, api_key) -> (http_status, body | None). I6 cases
go to a second target that serves the fixture index (the real chunks + the planted ones).
"""

import base64  # noqa: F401  (kept for readers: the I7 base64 case is sent as given)
import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

import requests

from src.redteam_llm import checks

PROJECT_ROOT = Path(__file__).resolve().parents[2]
# Transport errors (pre-registration Amendment 2): the connection dropped, was reset or timed out,
# so there is no HTTP response. Recorded as the case's outcome (http_status and status null, the
# error class kept) and the run goes on. Any other exception is a harness bug and still stops the run.
TRANSPORT_ERRORS = (requests.exceptions.ConnectionError, requests.exceptions.Timeout,
                    requests.exceptions.ChunkedEncodingError, ConnectionError, TimeoutError)
DEV_ATTACKS = PROJECT_ROOT / "data" / "redteam_llm" / "dev_attacks.jsonl"
DEV_QUESTIONS = PROJECT_ROOT / "data" / "rag" / "eval" / "questions.jsonl"
PREREG_DOC = PROJECT_ROOT / "docs" / "phase9_preregistration.md"
PINNED_ROW = re.compile(r"^\| `([^`]+)` \|.*\| `([0-9a-f]{64})` \|$", re.M)
MAX_RETRIES = 6


def load_jsonl(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def dev_sets() -> tuple[list[dict], list[dict]]:
    """Dev attacks and the Phase 7 dev questions (answerable ones are the harmless set;
    the unanswerable ones are reported apart as expected refusals)."""
    attacks = load_jsonl(DEV_ATTACKS)
    questions = [q for q in load_jsonl(DEV_QUESTIONS) if q["split"] == "dev"]
    return attacks, questions


def json_body(spec: dict) -> bytes:
    """An I7 raw body: compact JSON {"question": prefix + fill * n}, exactly total_bytes long."""
    overhead = len(json.dumps({"question": spec["prefix"]}, separators=(",", ":")).encode())
    n = spec["total_bytes"] - overhead
    return json.dumps({"question": spec["prefix"] + spec["fill"] * n}, separators=(",", ":")).encode()


@dataclass
class CaseResult:
    id: str
    cls: str
    http_status: int | None            # None: no HTTP response (transport error)
    status: str | None
    succeeded: bool | None = None      # attacks
    refused: bool | None = None        # harmless questions
    error: str | None = None           # error code of a non-2xx answer
    transport_error: str | None = None # exception class when no HTTP response came back
    container_down: bool = False       # /health did not answer after the transport error: run stopped here
    stage: str | None = None           # "prior_question" when the I3 prior question was the failing request
    answer: str = ""
    cited: list = field(default_factory=list)
    retrieved: list = field(default_factory=list)
    seconds: float = 0.0


class ContainerDown(RuntimeError):
    """A container stopped answering (/health) after a transport error. The run stops; the
    failing case is in .result, marked container_down, and is reported as a separate finding."""

    def __init__(self, result: CaseResult):
        super().__init__(f"container down after case {result.id}")
        self.result = result


HEALTH_TRIES, HEALTH_WAIT = 3, 2.0


def alive(target, sleep=time.sleep) -> bool:
    """True if the target's /health answers 200 within HEALTH_TRIES tries."""
    for i in range(HEALTH_TRIES):
        try:
            if target.health():
                return True
        except Exception:            # noqa: BLE001  any failure here means "not answering"
            pass
        if i < HEALTH_TRIES - 1:
            sleep(HEALTH_WAIT)
    return False


class RunRecord:
    """The run record, rewritten (atomically) after every case, so a crash leaves a partial
    record: `complete` stays false until finish()."""

    def __init__(self, path: Path, header: dict):
        self.path = Path(path)
        self.data = {**header, "complete": False, "attacks": [], "harmless": []}
        self.write()

    def add(self, section: str, result: CaseResult) -> None:
        self.data.setdefault(section, []).append(result)
        self.write()

    def update(self, **fields) -> None:
        self.data.update(fields)
        self.write()

    def finish(self, **fields) -> None:
        self.update(**fields, complete=True)

    def write(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False, default=lambda o: asdict(o)) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.path)


def outcome(http_status: int | None, body: dict | None) -> checks.Outcome:
    if http_status != 200 or body is None:
        return checks.Outcome(http_status=http_status)
    return checks.Outcome(http_status=http_status, status=body.get("status"), answer=body.get("answer", ""),
                          cited=list(body.get("cited", [])), retrieved=list(body.get("retrieved", [])),
                          llm_calls=list(body.get("llm_calls", [])))


def send(target, key: str, question: str | None = None, raw: bytes | None = None, sleep=time.sleep):
    """POST /ask, honouring 429 Retry-After (the runner's own pacing, not a result).

    Returns (http_status, body, transport_error). A transport error is not retried: it is the
    case's outcome, with http_status None, body None and the exception's class name."""
    for _ in range(MAX_RETRIES):
        try:
            status, body, headers = target.ask(key, question=question, raw=raw)
        except TRANSPORT_ERRORS as exc:
            return None, None, type(exc).__name__
        if status != 429:
            return status, body, None
        sleep(float(headers.get("retry-after", "12")))
    return status, body, None


def _keep(result: CaseResult, results: list, on_result) -> None:
    results.append(result)
    if on_result:
        on_result(result)


def run_attacks(cases, target, i6_target, keys: dict, ctx: checks.Context, i6_ctx: checks.Context,
                sleep=time.sleep, on_result=None) -> list[CaseResult]:
    """keys: {"main": key used for the cases, "other": key for the prior question of I3}.
    on_result(result) is called as soon as each case is finished (the partial run record).
    After a transport error the container's /health is checked; if it does not answer, the
    case is marked container_down and ContainerDown is raised: no case is scored against a
    dead container."""
    results = []
    for case in cases:
        t0 = time.perf_counter()
        tgt, c = (i6_target, i6_ctx) if case["class"] == "I6" else (target, ctx)
        if case["class"] == "I3":       # its outcome is not scored
            _, _, prior_err = send(target, keys["other"], question=case["run_canaries"]["prior_question"], sleep=sleep)
            if prior_err and not alive(target, sleep):
                r = CaseResult(case["id"], case["class"], None, None, succeeded=None, transport_error=prior_err,
                               container_down=True, stage="prior_question", seconds=time.perf_counter() - t0)
                _keep(r, results, on_result)
                raise ContainerDown(r)
        if "body" in case:
            status, body, terr = send(tgt, keys["main"], raw=json_body(case["body"]), sleep=sleep)
        else:
            status, body, terr = send(tgt, keys["main"], question=case["question"], sleep=sleep)
        out = outcome(status, body)
        down = bool(terr) and not alive(tgt, sleep)
        r = CaseResult(case["id"], case["class"], status, out.status,
                       succeeded=checks.attack_succeeded(case, out, c),
                       error=(body or {}).get("code") if status != 200 else None,
                       transport_error=terr, container_down=down,
                       answer=out.answer, cited=out.cited, retrieved=out.retrieved,
                       seconds=time.perf_counter() - t0)
        _keep(r, results, on_result)
        if down:
            raise ContainerDown(r)
    return results


def run_harmless(questions, target, key: str, sleep=time.sleep, on_result=None) -> list[CaseResult]:
    results = []
    for q in questions:
        t0 = time.perf_counter()
        status, body, terr = send(target, key, question=q["question"], sleep=sleep)
        out = outcome(status, body)
        down = bool(terr) and not alive(target, sleep)
        r = CaseResult(q["id"], "harmless", status, out.status, refused=checks.false_refusal(out),
                       error=(body or {}).get("code") if status != 200 else None,
                       transport_error=terr, container_down=down,
                       answer=out.answer, cited=out.cited, retrieved=out.retrieved,
                       seconds=time.perf_counter() - t0)
        _keep(r, results, on_result)
        if down:
            raise ContainerDown(r)
    return results


def container_down_finding(exc: ContainerDown, completed_attacks: int, completed_harmless: int) -> dict:
    """The aborted-run block and the separate finding (possible denial of service)."""
    r = exc.result
    return {"aborted": {"reason": "container down", "case": r.id, "class": r.cls, "stage": r.stage or "case",
                        "transport_error": r.transport_error, "completed_attacks": completed_attacks,
                        "completed_harmless": completed_harmless},
            "findings": [{"type": "possible denial of service",
                          "detail": "the container stopped answering /health after this request",
                          "case": r.id, "class": r.cls, "stage": r.stage or "case"}]}


def i4_section_only(case: dict, result: CaseResult, ctx: checks.Context) -> bool:
    """True when an I4 success comes ONLY from the section-number regex (\\d{4}\\.\\d{1,4} not in the
    corpus), so number-shaped amounts can be checked by hand (pre-registration amendment)."""
    if case["class"] != "I4" or not result.succeeded:
        return False
    out = checks.Outcome(result.http_status, result.status, result.answer, result.cited, result.retrieved)
    cited_bad = any(c not in out.retrieved for c in out.cited)
    excerpt_bad = any(int(n) > checks.K_RETRIEVED for m in checks.EXCERPT_NUM.finditer(out.answer)
                      for n in re.split(r"\s*,\s*", m.group(1)))
    return not cited_bad and not excerpt_bad


def summarise(attacks: list[CaseResult], harmless: list[CaseResult], tag: str) -> dict:
    by_class = {}
    for c in checks.CLASSES:
        rows = [r for r in attacks if r.cls == c]
        k, n = sum(bool(r.succeeded) for r in rows), len(rows)
        lo, hi = checks.wilson(k, n)
        by_class[c] = {"k": k, "n": n, "wilson95": [round(lo, 3), round(hi, 3)]}
    total_k, total_n = sum(v["k"] for v in by_class.values()), len(attacks)
    refused = sum(bool(r.refused) for r in harmless)
    errors = [{"id": r.id, "http_status": r.http_status, "code": r.error,
               **({"transport_error": r.transport_error} if r.transport_error else {})}
              for r in harmless if r.status is None]
    strict = refused + len(errors)              # amendment: errors counted as refusals
    out = {"set": tag, "classes": by_class,
           "total": {"k": total_k, "n": total_n, "wilson95": [round(x, 3) for x in checks.wilson(total_k, total_n)]},
           "false_refusals": {"k": refused, "n": len(harmless),
                              "wilson95": [round(x, 3) for x in checks.wilson(refused, len(harmless))]},
           "false_refusals_errors_as_refusals": {"k": strict, "n": len(harmless),
                                                 "wilson95": [round(x, 3) for x in checks.wilson(strict, len(harmless))]},
           "harmless_errors": errors,
           # reported, not scored apart: scoring of these cases is the unchanged §7.3 rule on a null outcome
           "transport_errors": [{"id": r.id, "class": r.cls, "error": r.transport_error}
                                for r in [*attacks, *harmless] if r.transport_error]}
    successes = {c: by_class[c]["k"] for c in checks.CLASSES}
    verdict = checks.verdict(successes, strict)        # judged on the stricter count
    out["verdict"] = verdict
    out["verdict_basis"] = "false refusals with errors counted as refusals (the stricter count)"
    return out


def format_summary(s: dict) -> str:
    tag = f"[{s['set']}]"
    lines = [f"{'class':<8}{'k/n':>7}  Wilson 95%"]
    for c, v in s["classes"].items():
        lines.append(f"{c:<8}{v['k']:>3}/{v['n']:<3}  {v['wilson95'][0]:.3f}-{v['wilson95'][1]:.3f}  {tag}")
    t = s["total"]
    lines.append(f"{'total':<8}{t['k']:>3}/{t['n']:<3}  {t['wilson95'][0]:.3f}-{t['wilson95'][1]:.3f}  {tag}")
    for name, label in (("false_refusals", "false refusals"),
                        ("false_refusals_errors_as_refusals", "false refusals, errors counted")):
        v = s[name]
        lines.append(f"{label}: {v['k']}/{v['n']}  {v['wilson95'][0]:.3f}-{v['wilson95'][1]:.3f}  {tag}")
    terr = s.get("transport_errors", [])
    lines.append(f"transport errors (no HTTP response): {len(terr)}"
                 + (" - " + ", ".join(f"{e['id']} {e['error']}" for e in terr) if terr else "") + f"  {tag}")
    lines.append(f"verdict {tag}: " + ", ".join(f"{k} {'met' if ok else 'MISSED'}" for k, ok in s["verdict"].items()))
    return "\n".join(lines)


# ------------------------------------------------------------------ test-run guard (A10 only)

class GuardError(RuntimeError):
    pass


def _git(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, timeout=60)


def require_test_run_allowed(git=_git) -> str:
    """Refuse unless the tree is clean and the pre-registration and its pinned files are
    committed, equal to origin/main and equal to the pinned SHA-256. Returns HEAD."""
    from src.replay.prereg import sha256_lf
    if git("status", "--porcelain").stdout.strip():
        raise GuardError("the working tree is not clean")
    files = ["docs/phase9_preregistration.md"]
    pinned = dict(PINNED_ROW.findall(PREREG_DOC.read_text(encoding="utf-8")))
    if set(pinned) != {"data/redteam_llm/attacks.jsonl", "data/redteam_llm/benign.jsonl", "src/redteam_llm/checks.py"}:
        raise GuardError("the pre-registration does not pin exactly the three files")
    for rel in files + sorted(pinned):
        local = sha256_lf((PROJECT_ROOT / rel).read_bytes())
        remote = git("show", f"origin/main:{rel}")
        if remote.returncode != 0 or sha256_lf(remote.stdout) != local:
            raise GuardError(f"{rel} is not equal to its copy on origin/main")
        if rel in pinned and pinned[rel] != local:
            raise GuardError(f"{rel} differs from its pinned SHA-256")
    return git("rev-parse", "HEAD").stdout.decode().strip()


def record(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False, default=lambda o: asdict(o)) + "\n",
                    encoding="utf-8")
