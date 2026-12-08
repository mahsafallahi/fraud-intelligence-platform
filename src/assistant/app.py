"""The RAG assistant over HTTP: POST /ask behind the Phase 9 security layer (docs/phase9_design.md §1.1, §5, §7).

    uvicorn src.assistant.app:create_app_from_env --factory --port 8001

One endpoint: question -> validated, cited answer or the fixed refusal. No tools, no card
data, no secrets in the process. Limits: body 8,192 bytes (413), JSON only (415), question
3–500 characters after removing invisible characters (422), one generation at a time with
two waiting (503 busy), Ollama timeout 60 s per call (504 llm_timeout), whole request 130 s
(504 timeout); Ollama down: 503 llm_unavailable / embedder_unavailable.

Environment (create_app_from_env): KEY_STORE_PATH (required), RAG_INDEX_DIR (default
data/rag/index), RAG_INDEX_SHA256 (default: the frozen index of
data/rag/eval/preregistration.json), OLLAMA_URL (default http://127.0.0.1:11434).
"""

import os
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, field_validator
from pydantic_core import PydanticCustomError

from src.assistant.guard import normalise_question
from src.assistant.service import (AskService, EmbedderUnavailable, LLMTimeout, LLMUnavailable)
from src.security.keys import KeyStore
from src.security.layer import Route, SecurityConfig, SecurityMiddleware
from src.security.logs import EventLogger
from src.security.ratelimit import AskGate, Busy, Limit

PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIN_CHARS, MAX_CHARS = 3, 500
LLM_TIMEOUT = 60.0
REQUEST_TIMEOUT = 130.0

ASK_ROUTES = {
    "/health": Route(scope=None),
    "/ask": Route(scope="ask", per_key=Limit(1 / 12, 2), daily=100, body_limit=8192),
}


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str

    @field_validator("question")
    @classmethod
    def visible_length(cls, value: str) -> str:
        q = normalise_question(value)
        if len(q) > MAX_CHARS:
            raise PydanticCustomError("question_too_long", "question has more than 500 characters")
        if len(q) < MIN_CHARS:
            raise PydanticCustomError("question_too_short", "question has fewer than 3 characters")
        return q


def _error(status: int, code: str, detail=None, headers=None) -> JSONResponse:
    body = {"code": code}
    if detail is not None:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body, headers=headers)


def create_app(service: AskService, security: SecurityConfig, gate: AskGate | None = None,
               request_timeout: float = REQUEST_TIMEOUT) -> FastAPI:
    gate = gate or AskGate(concurrency=1, queue=2)
    app = FastAPI(title="Regulation assistant", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.service, app.state.gate, app.state.security = service, gate, security

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        request.state.log["error"] = "validation_error"
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return _error(422, "validation_error", errors)

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/ask")
    async def ask(req: AskRequest, request: Request):
        log = request.state.log
        try:
            gate.enter()
        except Busy:
            log["error"] = "busy"
            return _error(503, "busy", headers={"Retry-After": "15"})

        def work():
            try:
                with gate.slot():
                    return service.ask(req.question)
            finally:
                gate.leave()       # only when the work really ends, also after a 504

        try:
            with anyio.fail_after(request_timeout):
                result = await anyio.to_thread.run_sync(work, abandon_on_cancel=True)
        except TimeoutError:
            log["error"] = "timeout"
            return _error(504, "timeout")
        except LLMTimeout:
            log["error"] = "llm_timeout"
            return _error(504, "llm_timeout")
        except LLMUnavailable:
            log["error"] = "llm_unavailable"
            return _error(503, "llm_unavailable")
        except EmbedderUnavailable:
            log["error"] = "embedder_unavailable"
            return _error(503, "embedder_unavailable")
        log.update(result.log_fields())
        return result.body(request.state.request_id)

    @app.middleware("http")
    async def state_log(request: Request, call_next):
        request.state.log = request.state.log if hasattr(request.state, "log") else {}
        try:
            return await call_next(request)
        except Exception as exc:       # unexpected: 500, only the exception type in the log
            request.state.log["error"] = f"internal_error:{type(exc).__name__}"
            return _error(500, "internal_error")

    app.add_middleware(SecurityMiddleware, config=security)
    return app


def pinned_index_sha256() -> str:
    import json
    path = PROJECT_ROOT / "data" / "rag" / "eval" / "preregistration.json"
    return json.loads(path.read_text(encoding="utf-8"))["fingerprint"]["index_manifest_sha256"]


def build_service(index_dir, index_sha256: str, ollama_url: str) -> AskService:
    """The frozen Phase 7 answerer over a hash-checked index (fail fast on any mismatch)."""
    from src.rag.config import RETRIEVAL, TAU, build_retriever
    from src.rag.corpus import load_manifest
    from src.rag.embed import OllamaEmbedder
    from src.rag.index import MANIFEST_FILE, IndexMismatch, load_index
    from src.rag.llm import OllamaChat
    from src.rag.runmeta import file_sha256

    index_dir = Path(index_dir)
    if file_sha256(index_dir / MANIFEST_FILE) != index_sha256:
        raise IndexMismatch("index manifest differs from the pinned SHA-256")
    hashes = {d["doc_id"]: d["sha256"] for d in load_manifest()["documents"]}
    frame, embeddings, _ = load_index(index_dir, hashes)
    embedder = OllamaEmbedder(base_url=ollama_url, timeout=LLM_TIMEOUT)
    retriever = build_retriever(frame, embeddings, embedder, RETRIEVAL)
    records = frame.set_index("chunk_id", drop=False).to_dict("index")
    llm = OllamaChat(base_url=ollama_url, timeout=LLM_TIMEOUT)
    return AskService(retriever, llm, records, tau=TAU, k=RETRIEVAL["k"])


def create_app_from_env() -> FastAPI:
    path = os.environ.get("KEY_STORE_PATH")
    if not path:
        raise RuntimeError("KEY_STORE_PATH is not set: the assistant does not start without a key store")
    log = EventLogger("fraud_assistant")
    keys = KeyStore(path, on_event=log)
    service = build_service(os.environ.get("RAG_INDEX_DIR", PROJECT_ROOT / "data" / "rag" / "index"),
                            os.environ.get("RAG_INDEX_SHA256") or pinned_index_sha256(),
                            os.environ.get("OLLAMA_URL", "http://127.0.0.1:11434"))
    log({"event": "startup", "workers": int(os.environ.get("UVICORN_WORKERS", "1")),
         "key_store_keys": len(keys)})
    return create_app(service, SecurityConfig(keys=keys, routes=ASK_ROUTES, log=log))
