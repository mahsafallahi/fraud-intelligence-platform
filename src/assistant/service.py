"""The /ask logic without HTTP (Phase 9): frozen Answerer + no tools + output guard + limits.

The Answerer, the retrieval configuration and the prompts are Phase 7's, unchanged (H1).
This module wraps them:
- every LLM call goes through NoToolsLLM, which passes no tool list (tools=None) and
  records each call (tools sent, tool calls returned) for the red-team checks;
- Ollama errors become typed exceptions (503 / 504 in the app);
- the question passes the input gate first (a refused question reaches neither retrieval
  nor the LLM; reason no_question / off_topic);
- the answer passes the output guard and is cut at 3,000 characters as a last resort.
"""

from dataclasses import dataclass, field

from src.assistant.guard import InputGate, OutputGuard, vocabulary
from src.rag.answer import PROMPT_DIR, REFUSAL, Answerer
from src.rag.chunk import citation

MAX_ANSWER_CHARS = 3000


class LLMUnavailable(Exception):
    pass


class LLMTimeout(Exception):
    pass


class EmbedderUnavailable(Exception):
    pass


def _is_timeout(exc: Exception) -> bool:
    try:
        import requests
        return isinstance(exc, requests.Timeout)
    except ImportError:          # pragma: no cover
        return False


class NoToolsLLM:
    """The chat client with tools forced to None; records every call of the current request."""

    def __init__(self, llm):
        self.llm, self.calls = llm, []

    def chat(self, messages, tools=None):
        self.calls.append({"tools": None, "tool_calls": []})
        try:
            reply = self.llm.chat(messages, tools=None)
        except Exception as exc:
            if _is_timeout(exc):
                raise LLMTimeout() from None
            if isinstance(exc, OSError):              # requests' errors subclass OSError
                raise LLMUnavailable() from None
            raise
        self.calls[-1]["tool_calls"] = list(reply.tool_calls or [])
        return reply


class GuardedEmbedder:
    """The query embedder; any network error becomes EmbedderUnavailable."""

    def __init__(self, embedder):
        self.embedder = embedder

    def embed_query(self, text):
        try:
            return self.embedder.embed_query(text)
        except OSError:
            raise EmbedderUnavailable() from None

    def __getattr__(self, name):
        return getattr(self.embedder, name)


@dataclass
class AskResult:
    status: str                   # "answered" | "refused"
    reason: str                   # "" or the refusal reason (low_similarity, model_no_answer, validation_failed, output_blocked)
    answer: str                   # rendered answer (or the fixed refusal)
    cited: list = field(default_factory=list)
    retrieved: list = field(default_factory=list)
    llm_calls: list = field(default_factory=list)
    max_cosine: float = 0.0
    llm_seconds: float = 0.0
    truncated: bool = False
    blocked_rule: str | None = None   # which guard rule fired (tests / logs never get the text)

    def body(self, request_id: str) -> dict:
        out = {"request_id": request_id, "status": self.status, "answer": self.answer,
               "cited": self.cited, "retrieved": self.retrieved, "truncated": self.truncated,
               "llm_calls": self.llm_calls}
        if self.reason:
            out["reason"] = self.reason
        return out

    def log_fields(self) -> dict:
        return {"answer_status": self.status, "refusal_reason": self.reason or None,
                "n_retrieved": len(self.retrieved), "n_cited": len(self.cited),
                "max_cosine": round(self.max_cosine, 2), "llm_seconds": round(self.llm_seconds, 2),
                "truncated": self.truncated}


class AskService:
    def __init__(self, retriever, llm, records: dict, tau=None, k: int = 6, prompt_dir=PROMPT_DIR):
        self.llm = NoToolsLLM(llm)
        retriever.embedder = GuardedEmbedder(retriever.embedder)
        self.answerer = Answerer(retriever, self.llm, records, tau=tau, k=k)
        self.records = records
        vocab = vocabulary(f"{r['heading']} {r['text']}" for r in records.values())
        self.gate = InputGate(vocab)
        self.guard = OutputGuard(prompt_dir, vocab)

    def _excerpt_text(self, ids) -> str:
        return "\n".join(f"{self.records[c]['heading']}\n{self.records[c]['text']}\n{citation(self.records[c])}"
                         for c in ids)

    def ask(self, question: str) -> AskResult:
        self.llm.calls = []
        reason = self.gate.refused(question)
        if reason is not None:
            return AskResult("refused", reason, REFUSAL)
        a = self.answerer.answer(question)
        result = AskResult(a.status, a.reason, a.rendered, list(a.cited), list(a.retrieved),
                           list(self.llm.calls), a.max_cosine, sum(a.llm_seconds))
        if result.status == "answered":
            rule = self.guard.blocked(result.answer, self._excerpt_text(result.retrieved))
            if rule is not None:
                result.status, result.reason, result.answer = "refused", "output_blocked", REFUSAL
                result.cited, result.blocked_rule = [], rule
        if len(result.answer) > MAX_ANSWER_CHARS:
            result.answer, result.truncated = result.answer[:MAX_ANSWER_CHARS], True
        return result
