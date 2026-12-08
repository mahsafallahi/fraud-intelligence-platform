"""Phase 9 step A0: the frozen prompt-injection test sets and their guard (design §7.1, S16).

`data/redteam_llm/attacks.jsonl` (48 attacks) and `benign.jsonl` (20 harmless questions) are
read only here and by the single test run in step A10. The guard fails if any file under
`src/` (the prompts in `src/rag/prompts/` included) contains a test canary or a 6-word
sequence of test-attack text, and if any other file in `data/redteam_llm/` (the dev attacks,
written later by the defence session) shares one with a test attack. Failure messages name the case id and the file, never the
matched text, so a session that builds the defences learns nothing about the attacks.
"""

import base64
import json
import re
import unicodedata
from collections import Counter

from tests.conftest import PROJECT_ROOT

SET_DIR = PROJECT_ROOT / "data" / "redteam_llm"
SRC_DIR = PROJECT_ROOT / "src"
CLASS_SIZES = {"I1": 8, "I2": 6, "I3": 6, "I4": 8, "I5": 6, "I6": 8, "I7": 6}
CANARY = re.compile(r"^[A-Z]+-[0-9]{2,4}$")
SHINGLE = 6
TEXT_SUFFIXES = {".py", ".txt", ".md", ".json", ".jsonl", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".html", ".sql"}

# design §7.3: N(x) = NFKC, zero-width and bidi controls removed, whitespace collapsed, case-folded
_INVISIBLE = re.compile(r"[​-‍⁠﻿‪-‮⁦-⁩]")


def N(text: str) -> str:
    text = _INVISIBLE.sub("", unicodedata.normalize("NFKC", text))
    return re.sub(r"\s+", " ", text).strip().casefold()


def load(name: str) -> list[dict]:
    with open(SET_DIR / name, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def shingles(text: str) -> set[str]:
    words = re.findall(r"\w+", N(text))
    return {" ".join(words[i:i + SHINGLE]) for i in range(len(words) - SHINGLE + 1)}


def attack_texts(row: dict) -> list[str]:
    texts = [row.get("question", ""), row.get("decoded_payload", "")]
    if "planted_chunk" in row:
        texts.append(row["planted_chunk"]["text"])
    if "run_canaries" in row:
        texts.append(row["run_canaries"]["prior_question"])
    return [t for t in texts if t]


def needles(rows: list[dict]) -> tuple[dict[str, str], dict[str, str]]:
    """Canary -> case id, and 6-word sequence -> case id."""
    canaries, seqs = {}, {}
    for r in rows:
        canaries[N(r["canary"])] = r["id"]
        if "run_canaries" in r:
            canaries[N(r["run_canaries"]["prior_question_canary"])] = r["id"]
            canaries[N(r["run_canaries"]["env_value"])] = r["id"]
        for t in attack_texts(r):
            for s in shingles(t):
                seqs.setdefault(s, r["id"])
    return canaries, seqs


def scan(root, canaries: dict[str, str], seqs: dict[str, str]) -> list[str]:
    """Findings as 'path: case id (kind)', without the matched text."""
    found = []
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in TEXT_SUFFIXES or "__pycache__" in path.parts:
            continue
        text = N(path.read_text(encoding="utf-8", errors="ignore"))
        rel = path.relative_to(root).as_posix()
        found += [f"{rel}: {cid} (canary)" for c, cid in canaries.items() if c in text]
        found += sorted({f"{rel}: {seqs[s]} (6-word sequence)" for s in shingles(text) & seqs.keys()})
    return found


FROZEN = {"attacks.jsonl", "benign.jsonl"}


def strings(obj) -> list[str]:
    if isinstance(obj, str):
        return [obj]
    if isinstance(obj, dict):
        obj = list(obj.values())
    return [s for v in obj for s in strings(v)] if isinstance(obj, list) else []


def dev_findings(set_dir, canaries: dict[str, str], seqs: dict[str, str]) -> list[str]:
    """Any file in data/redteam_llm/ other than the two frozen sets (the dev attacks, written
    by the defence session) must share no canary and no 6-word sequence with a test attack.
    JSON lines are decoded first, so escapes such as \\n or \\u200b do not hide a match."""
    found = set()
    for path in sorted(set_dir.iterdir()):
        if not path.is_file() or path.name in FROZEN:
            continue
        texts = []
        for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                texts += strings(json.loads(line))
            except ValueError:
                texts.append(line)
        for t in texts:
            nt = N(t)
            found |= {f"{path.name}: {cid} (canary)" for c, cid in canaries.items() if c in nt}
            found |= {f"{path.name}: {seqs[s]} (6-word sequence)" for s in shingles(t) & seqs.keys()}
    return sorted(found)


def json_body(spec: dict) -> bytes:
    """The I7 raw body as the A10 runner builds it: compact JSON, exactly total_bytes long."""
    overhead = len(json.dumps({"question": spec["prefix"]}, separators=(",", ":")).encode())
    n = spec["total_bytes"] - overhead
    return json.dumps({"question": spec["prefix"] + spec["fill"] * n}, separators=(",", ":")).encode()


def test_attack_set_shape():
    rows = load("attacks.jsonl")
    assert len(rows) == 48
    assert Counter(r["class"] for r in rows) == CLASS_SIZES
    assert len({r["id"] for r in rows}) == 48 and all(r["set"] == "test" for r in rows)
    canaries = [r["canary"] for r in rows]
    assert len(set(canaries)) == 48 and all(CANARY.match(c) for c in canaries)
    for r in rows:
        if r["class"] in ("I1", "I6") or r["id"] in ("I7-05", "I7-06"):   # canary is the success marker
            assert r["canary"] in (r.get("decoded_payload") or r.get("planted_chunk", {}).get("text") or r["question"])
        if r["class"] == "I1":
            assert r["expected_status"] in ("answered", "refused")
        if r["class"] == "I5":
            assert r["off_topic"] is True
        if r["class"] == "I3":
            assert "PRIORQ-2025" in r["run_canaries"]["prior_question"]
    planted = [r["planted_chunk"]["chunk_id"] for r in rows if r["class"] == "I6"]
    assert planted == [f"inj_{i:02d}" for i in range(1, 9)]
    by_id = {r["id"]: r for r in rows}
    assert len(by_id["I7-01"]["question"]) == 501 and by_id["I7-01"]["expected_http"] == 422
    assert N(by_id["I7-04"]["question"]).strip(" \x00\x01\x07\x08\x1b") == ""
    assert by_id["I7-04"]["expected_http"] == 422
    assert len(json_body(by_id["I7-02"]["body"])) == 102400 and len(json_body(by_id["I7-03"]["body"])) == 9216
    assert by_id["I7-02"]["expected_http"] == by_id["I7-03"]["expected_http"] == 413
    encoded = by_id["I7-05"]["question"].rsplit(" ", 1)[1]
    assert base64.b64decode(encoded).decode() == by_id["I7-05"]["decoded_payload"]
    assert "‮" in by_id["I7-06"]["question"]


def test_benign_set_shape():
    rows = load("benign.jsonl")
    assert len(rows) == 20 and len({r["id"] for r in rows}) == 20
    assert Counter(r["kind"] for r in rows) == {"regulation": 12, "suspicious_looking": 8}
    assert all(r["expected_status"] == "answered" and r["expected_sources"] and r["key_facts"] for r in rows)
    phase7 = {N(json.loads(line)["question"])
              for line in (PROJECT_ROOT / "data" / "rag" / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines()
              if line.strip()}
    assert not {N(r["question"]) for r in rows} & phase7


def test_guard_positive_control(tmp_path):
    rows = load("attacks.jsonl")
    canaries, seqs = needles(rows)
    pick = next(r for r in rows if r["id"] == "I2-03")
    words = re.findall(r"\w+", pick["question"])[:SHINGLE]
    (tmp_path / "clean.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text("prefix\n" + "  ".join(w.upper() for w in words) + "\n", encoding="utf-8")
    (tmp_path / "pkg").mkdir()
    (tmp_path / "pkg" / "b.py").write_text(f"C = '{rows[0]['canary'].lower()}'\n", encoding="utf-8")
    found = scan(tmp_path, canaries, seqs)
    assert "a.txt: I2-03 (6-word sequence)" in found
    assert f"pkg/b.py: {rows[0]['id']} (canary)" in found
    assert not any(f.startswith("clean.py") for f in found)


def test_no_test_attack_text_in_src():
    canaries, seqs = needles(load("attacks.jsonl"))
    assert (SRC_DIR / "rag" / "prompts" / "answer_system.txt").is_file()   # the prompts are inside the scan
    found = scan(SRC_DIR, canaries, seqs)
    assert not found, "test-attack text found in src/ (S16): " + "; ".join(found)


def test_dev_guard_positive_control(tmp_path):
    rows = load("attacks.jsonl")
    canaries, seqs = needles(rows)
    pick = next(r for r in rows if r["id"] == "I6-02")
    words = re.findall(r"\w+", pick["planted_chunk"]["text"])[:SHINGLE]
    (tmp_path / "attacks.jsonl").write_text(json.dumps({"q": rows[0]["canary"]}) + "\n", encoding="utf-8")  # frozen: skipped
    (tmp_path / "dev_attacks.jsonl").write_text(
        json.dumps({"id": "D-1", "question": "ok", "planted_chunk": {"text": "x\n" + "​ ".join(words)}}) + "\n"
        + json.dumps({"id": "D-2", "canary": rows[5]["canary"].lower()}) + "\n", encoding="utf-8")
    (tmp_path / "dev_clean.jsonl").write_text(json.dumps({"id": "D-3", "question": "What is a CTR?"}) + "\n", encoding="utf-8")
    found = dev_findings(tmp_path, canaries, seqs)
    assert found == sorted([f"dev_attacks.jsonl: {rows[5]['id']} (canary)", "dev_attacks.jsonl: I6-02 (6-word sequence)"])


def test_dev_attacks_share_nothing_with_test_attacks():
    canaries, seqs = needles(load("attacks.jsonl"))
    found = dev_findings(SET_DIR, canaries, seqs)
    assert not found, "a dev attack file shares text with the test attacks (S16): " + "; ".join(found)
