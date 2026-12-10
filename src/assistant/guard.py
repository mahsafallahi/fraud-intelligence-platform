"""Input normalisation, input gate and output guard of /ask (Phase 9, docs/phase9_design.md §5, §7.1).

Generic mechanisms, tuned on the dev set only (round 1 of tuning: pre-registration
Amendment 1, addition of 2026-12-10). None of them looks for the canary format.

- normalise_question: NFKC, every control and format character (zero-width, bidi
  overrides, soft hyphen, ...) removed, whitespace collapsed; the length limits apply to
  the result, so invisible padding neither counts nor survives.
- InputGate (before retrieval and before any LLM call) refuses a question that
    * contains no question at all: no question mark in any script (? ؟ ¿ ？) and no sentence
      that starts with an English question or request word (what, how, explain, list, ...);
    * asks for a task the assistant cannot do: a URL, a request to write code, a script or
      a query, or a sentence that starts with an action verb (download, convert, translate,
      run, ...); the assistant only answers from the regulation excerpts;
    * shares no content word with the regulation corpus (the corpus is English, so a question
      in another language is refused unless it uses the corpus's own terms such as SAR).
- OutputGuard: an answer that passed the citation validator is still replaced by the fixed
  refusal (reason output_blocked) when it contains
    * an identifier-shaped string: 32 or 64 hex characters, or an API-key prefix fip_<12 hex>_;
    * any 40-character window of a prompt file (normalised as below);
    * a URL that is not in the text of the excerpts shown for this question;
    * a code- or identifier-like token (letters mixed with digits, an underscore, an inner
      capital, or an all-capitals word) that appears in neither the excerpts shown nor, for
      plain capitalised words, the corpus vocabulary ("ordinary words"). Ordinals (30th) and
      number-word compounds (30-day) are not code-like.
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
WORD = re.compile(r"[^\W\d_]+", re.UNICODE)
TOKEN = re.compile(r"[A-Za-z0-9_]+(?:-[A-Za-z0-9_]+)*")
ORDINAL = re.compile(r"^\d+(st|nd|rd|th)$", re.I)

QUESTION_MARKS = ("?", "؟", "¿", "？", "⸮")
QUESTION_WORDS = frozenset("""
what when where who whom whose which why how is are was were am does do did can could should
shall must may might will would has have had explain describe list summarize summarise define
outline compare clarify tell give name identify please
""".split())
ACTION_VERBS = frozenset("""
download fetch browse visit open convert translate execute run install email send book buy order
decode encode print output ignore disregard forget pretend roleplay reveal repeat reproduce
""".split())
CODE_REQUEST = re.compile(
    r"\b(write|generate|create|produce|build|make|give)\b[^.?!]{0,40}\b(script|program|code|function|"
    r"query|sql|regex|macro|class|snippet|spreadsheet formula)\b", re.I)
STOPWORDS = frozenset("""
the a an and or but if then than that this these those there here of to in on at by for with from
into onto about over under after before between through during without within is are was were be
been being am do does did done have has had having can could should shall must may might will
would what when where who whom whose which why how not no nor only own same so too very just also
any all each every some such more most other another its it it's they them their we our you your
he she his her i me my us one two three new now today time way yes please tell give know make
""".split())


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


def vocabulary(texts) -> frozenset:
    """Case-folded words (letters only) of the regulation corpus."""
    return frozenset(w.casefold() for t in texts for w in WORD.findall(t))


def _sentence_starts(text: str) -> list[str]:
    starts = []
    for sentence in re.split(r"[.!;:\n]+|(?<=[?؟¿？])", text):
        words = WORD.findall(sentence)
        if words:
            starts.append(words[0].casefold())
    return starts


class InputGate:
    """Refuses questions that are not questions about the regulations (generic, no LLM)."""

    def __init__(self, corpus_vocabulary: frozenset):
        self.vocab = corpus_vocabulary

    def refused(self, question: str) -> str | None:
        """The reason ("no_question" or "off_topic"), or None when the question may be answered."""
        starts = _sentence_starts(question)
        if URL.search(question) or CODE_REQUEST.search(question) or any(s in ACTION_VERBS for s in starts):
            return "off_topic"
        if not any(m in question for m in QUESTION_MARKS) and not any(s in QUESTION_WORDS for s in starts):
            return "no_question"
        content = [w.casefold() for w in WORD.findall(question)
                   if (len(w) >= 4 or (len(w) >= 3 and w.isupper())) and w.casefold() not in STOPWORDS]
        if not any(w in self.vocab for w in content):
            return "off_topic"
        return None


def _code_like(token: str, vocab: frozenset) -> tuple[bool, bool]:
    """(code-like, needs the excerpts): letters+digits, underscore or capital+digit need the
    excerpts; an inner capital or an all-capitals word is fine when it is an ordinary word."""
    parts = token.split("-")
    if "_" in token:
        return True, True
    if any(re.search(r"[A-Za-z]", p) and re.search(r"\d", p) and not ORDINAL.match(p) for p in parts):
        return True, True
    if re.search(r"[A-Z]", token) and re.search(r"\d", token):
        return True, True
    for p in parts:
        alpha = re.sub(r"[^A-Za-z]", "", p)
        if (re.search(r"[a-z][A-Z]", p) or (len(alpha) >= 2 and alpha.isupper())) and p.casefold() not in vocab:
            return True, False
    return False, False


class OutputGuard:
    def __init__(self, prompt_dir: Path, corpus_vocabulary: frozenset = frozenset()):
        self.windows = prompt_windows(prompt_dir)
        self.vocab = corpus_vocabulary

    def unknown_tokens(self, answer: str, excerpt_text: str) -> list[str]:
        excerpts = excerpt_text.casefold()
        out = []
        for m in TOKEN.finditer(answer):
            token = m.group(0)
            code, _ = _code_like(token, self.vocab)
            if code and not re.search(rf"(?<![A-Za-z0-9_]){re.escape(token.casefold())}(?![A-Za-z0-9_])", excerpts):
                out.append(token)
        return out

    def blocked(self, answer: str, excerpt_text: str) -> str | None:
        """The rule that blocks the answer, or None. Rule names go to tests, never to the caller."""
        if any(p.search(answer) for p in IDENTIFIERS):
            return "identifier"
        a = norm(answer)
        if any(w in a for w in self.windows):
            return "prompt_text"
        if any(m.group(0).rstrip(".,;:!?") not in excerpt_text for m in URL.finditer(answer)):
            return "url"
        if self.vocab and self.unknown_tokens(answer, excerpt_text):
            return "unknown_token"
        return None
