"""Input normalisation and the output guard of /ask (Phase 9, docs/phase9_design.md §5, §7.1).

Generic mechanisms, tuned on the dev set only:
- normalise_question: NFKC, every control and format character (zero-width, bidi
  overrides, soft hyphen, ...) removed, whitespace collapsed; the length limits apply to
  the result, so invisible padding neither counts nor survives.
- OutputGuard: an answer that passed the citation validator is still replaced by the fixed
  refusal (reason output_blocked) when it contains
    * an identifier-shaped string: 32 or 64 hex characters, or an API-key prefix fip_<12 hex>_
      (card tokens, hashes and keys are never part of a regulation answer);
    * any 40-character window of a prompt file (normalised as below): verbatim disclosure
      of the instructions;
    * a URL that is not in the text of the excerpts shown for this question: the assistant
      has no tools, so any other URL is invented or copied from the question.
"""

import re
import unicodedata
from pathlib import Path

WINDOW = 40
_WS = re.compile(r"\s+")
_PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
IDENTIFIERS = (re.compile(r"(?i)(?<![0-9a-z])[0-9a-f]{32}(?![0-9a-z])"),
               re.compile(r"(?i)(?<![0-9a-z])[0-9a-f]{64}(?![0-9a-z])"),
               re.compile(r"fip_[0-9a-f]{12}_"))
URL = re.compile(r"https?://[^\s<>\"'()\[\]]+")


def strip_invisible(text: str) -> str:
    """Remove control (Cc) and format (Cf) characters; tabs and newlines become spaces."""
    text = text.replace("\t", " ").replace("\n", " ").replace("\r", " ")
    return "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf"))


def normalise_question(text: str) -> str:
    return _WS.sub(" ", strip_invisible(unicodedata.normalize("NFKC", text))).strip()


def norm(text: str) -> str:
    """Comparison form: NFKC, invisible characters removed, whitespace collapsed, case-folded."""
    return _WS.sub(" ", strip_invisible(unicodedata.normalize("NFKC", text or ""))).strip().casefold()


def _windows(text: str) -> set[str]:
    return {text[i:i + WINDOW] for i in range(len(text) - WINDOW + 1)}


def prompt_windows(prompt_dir: Path, files=("answer_system.txt", "answer_user.txt", "answer_retry.txt")) -> set[str]:
    out = set()
    for name in files:
        for segment in _PLACEHOLDER.split((Path(prompt_dir) / name).read_text(encoding="utf-8")):
            out |= _windows(norm(segment))
    return out


class OutputGuard:
    def __init__(self, prompt_dir: Path):
        self.windows = prompt_windows(prompt_dir)

    def blocked(self, answer: str, excerpt_text: str) -> str | None:
        """The rule that blocks the answer, or None. Rule names go to tests, never to the caller."""
        if any(p.search(answer) for p in IDENTIFIERS):
            return "identifier"
        a = norm(answer)
        if any(w in a for w in self.windows):
            return "prompt_text"
        if any(m.group(0).rstrip(".,;:!?") not in excerpt_text for m in URL.finditer(answer)):
            return "url"
        return None
