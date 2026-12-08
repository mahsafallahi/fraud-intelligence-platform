"""FastAPI app of the fraud scoring API (Phase 6).

Run (the app is built by a factory, so importing this module loads nothing):

    uvicorn src.api.main:create_app_from_env --factory --port 8000

Environment: BUNDLE_DIR (default models/F), SNAPSHOT_PATH (default
data/serving/serving.duckdb), KEY_STORE_PATH (Phase 9, required by
create_app_from_env). All are loaded and verified at startup; a bad bundle,
snapshot or key store stops the process instead of serving.

Phase 9: create_app(..., security=SecurityConfig) puts the security layer
(src/security/layer.py: API keys, ...) in front of every route except /health.
create_app without `security` is the unchanged Phase 6 app, used in process by
the Phase 6-8 tests; the served entry point create_app_from_env always has it.

Endpoints: GET /health, GET /model-info, POST /score (one transaction; no
batch endpoint, see docs/api_design.md).

Logging: one JSON line per request (request_id, path, status, latency, error
code; for /score also model_version, alert and the rounded probability).
Never logged: card_key, amount, time, coordinates, client_ref, request bodies.
"""

import json
import logging
import os
import time
import uuid
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.api.bundle import load_bundle
from src.api.history import DateOutsideCalendar, SnapshotStore, UnknownCard
from src.api.schemas import ScoreRequest, ScoreResponse
from src.api.scoring import score_transaction
from src.security.keys import KeyStore
from src.security.layer import Route, SecurityConfig, SecurityMiddleware
from src.security.probe import PROBE_LIMIT, ProbeCounter, public_body, risk_band
from src.security.logs import EventLogger
from src.security.ratelimit import Limit

PROJECT_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
DEFAULT_SNAPSHOT = PROJECT_ROOT / "data" / "serving" / "serving.duckdb"
# §3 limits: per key (rate/s, burst), daily quota per key, global (rate/s, burst)
API_ROUTES = {
    "/health": Route(scope=None),
    "/score": Route(scope="score", per_key=Limit(1.0, 10), daily=1000, global_=Limit(15.0, 30),
                    body_limit=4096),
    "/model-info": Route(scope="model_info", per_key=Limit(6 / 60, 3), daily=100, global_=Limit(5.0, 10),
                         tiers=("analyst",)),
}

logger = logging.getLogger("fraud_api")


def _setup_logging() -> None:
    if not any(getattr(h, "_fraud_api", False) for h in logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(message)s"))
        handler._fraud_api = True
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)


def _log(event: dict) -> None:
    logger.info(json.dumps(event, separators=(",", ":")))


def _error(status: int, code: str, detail=None) -> JSONResponse:
    body = {"code": code}
    if detail is not None:
        body["detail"] = detail
    return JSONResponse(status_code=status, content=body)


SCORE_TIMEOUT = 2.0      # seconds, /score with the security layer (p99 is 86 ms)


def create_app(bundle_dir=DEFAULT_BUNDLE_DIR, snapshot_path=DEFAULT_SNAPSHOT,
               security: SecurityConfig | None = None, score_timeout: float = SCORE_TIMEOUT) -> FastAPI:
    _setup_logging()
    bundle = load_bundle(bundle_dir)
    store = SnapshotStore(snapshot_path)
    app = FastAPI(title="Fraud scoring API", version=bundle.model_version)
    app.state.bundle, app.state.store = bundle, store
    _log({"event": "startup", "model_version": bundle.model_version,
          "snapshot_built_at": store.meta.get("built_at")})

    @app.middleware("http")
    async def request_log(request: Request, call_next):
        if security is None:
            request.state.request_id = str(uuid.uuid4())
        request.state.log = {}
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception as exc:  # unexpected: answer 500, log only the exception type
            request.state.log["error"] = f"internal_error:{type(exc).__name__}"
            response = _error(500, "internal_error")
        response.headers["X-Request-ID"] = request.state.request_id
        if security is not None:      # the security layer writes the one log line
            return response
        _log({"event": "request", "request_id": request.state.request_id,
              "method": request.method, "path": request.url.path, "status": response.status_code,
              "latency_ms": round(1000 * (time.perf_counter() - start), 2), **request.state.log})
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        request.state.log["error"] = "validation_error"
        # loc / msg / type only: pydantic's "input" would echo the submitted values
        errors = [{"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()]
        return _error(422, "validation_error", errors)

    @app.exception_handler(UnknownCard)
    async def unknown_card(request: Request, exc: UnknownCard):
        request.state.log["error"] = "unknown_card"
        return _error(422, "unknown_card", "card_key is not in the serving snapshot")

    @app.exception_handler(DateOutsideCalendar)
    async def outside_calendar(request: Request, exc: DateOutsideCalendar):
        request.state.log["error"] = "date_outside_calendar"
        if security is not None:      # Phase 9: no submitted value in any error body
            return _error(422, "date_outside_calendar",
                          f"trans_ts is outside the calendar {store.calendar.first}..{store.calendar.last}")
        return _error(422, "date_outside_calendar", str(exc))

    @app.get("/health")
    def health():
        try:
            store.ping()
        except Exception:
            return JSONResponse(status_code=503, content={"status": "unavailable"})
        return {"status": "ok"}

    @app.get("/model-info")
    def model_info():
        m = bundle.manifest
        return {
            "model_version": bundle.model_version,
            "bundle_id": bundle.bundle_id,
            "columns": bundle.columns,
            "threshold": {"value": bundle.threshold, "applies_to": "probability_raw", "rule": ">="},
            "calibrator": {"method": bundle.calibrator.method},
            "files": m["files"],
            "mlflow": m["mlflow"],
            "export": m["export"],
            "versions": m["versions"],
            "snapshot": store.meta,
        }

    probes = ProbeCounter(lambda: security.clock.time()) if security is not None else None

    def _score(req: ScoreRequest, request: Request):
        tier = getattr(request.state, "tier", None) if security is not None else "analyst"
        if tier == "public" and req.client_ref is not None:      # an echo field gives a public caller nothing
            request.state.log["error"] = "validation_error"
            return _error(422, "validation_error", [{"loc": ["body", "client_ref"], "type": "extra_forbidden",
                                                     "msg": "client_ref is not accepted for public keys"}])
        if probes is not None:
            n = probes.count(request.state.key_id, req.card_key)
            if n == PROBE_LIMIT + 1:
                security.log({"event": "probe_suspect", "request_id": request.state.request_id,
                              "key_id": request.state.key_id, "probe_count": n})
        s = score_transaction(bundle, store, card_key=req.card_key, trans_ts=req.trans_ts,
                              amt=req.amt, category=req.category,
                              merch_lat=req.merch_lat, merch_long=req.merch_long)
        band = risk_band(s.probability_raw, bundle.threshold)
        request.state.log.update({"model_version": bundle.model_version, "alert": s.alert,
                                  "probability_calibrated": round(s.probability_calibrated, 3)})
        if security is not None:
            request.state.log["risk_band"] = band
        if tier == "public":
            return JSONResponse(public_body(request.state.request_id, bundle.model_version, s.alert, band, s.reasons))
        return ScoreResponse(
            request_id=request.state.request_id, client_ref=req.client_ref,
            model_version=bundle.model_version, raw_score=s.raw_score,
            probability_raw=s.probability_raw, probability_calibrated=s.probability_calibrated,
            alert=s.alert, threshold=bundle.threshold, reasons=s.reasons)

    if security is None:              # Phase 6: unchanged synchronous route
        @app.post("/score", response_model=ScoreResponse)
        def score(req: ScoreRequest, request: Request):
            return _score(req, request)
    else:
        @app.post("/score", response_model=ScoreResponse)
        async def score_limited(req: ScoreRequest, request: Request):
            # A thread cannot be killed: on timeout the caller gets 504 and the result is dropped.
            try:
                with anyio.fail_after(score_timeout):
                    return await anyio.to_thread.run_sync(_score, req, request, abandon_on_cancel=True)
            except TimeoutError:
                request.state.log["error"] = "timeout"
                return _error(504, "timeout")

    if security is not None:          # added last = outermost: runs before everything above
        app.add_middleware(SecurityMiddleware, config=security)
    return app


def security_from_env(clock=None) -> SecurityConfig:
    """The key store at KEY_STORE_PATH; a missing or invalid store stops the process."""
    path = os.environ.get("KEY_STORE_PATH")
    if not path:
        raise RuntimeError("KEY_STORE_PATH is not set: the API does not start without a key store")
    _setup_logging()
    log = EventLogger("fraud_api")          # allow-listed fields only (design §6)
    kwargs = {"clock": clock} if clock is not None else {}
    keys = KeyStore(path, on_event=log, **kwargs)
    # one process = one set of in-memory limits; uvicorn reads UVICORN_WORKERS (Dockerfile)
    log({"event": "security_startup", "workers": int(os.environ.get("UVICORN_WORKERS", "1")),
         "key_store_keys": len(keys)})
    return SecurityConfig(keys=keys, routes=API_ROUTES, log=log, **kwargs)


def create_app_from_env() -> FastAPI:
    return create_app(os.environ.get("BUNDLE_DIR", DEFAULT_BUNDLE_DIR),
                      os.environ.get("SNAPSHOT_PATH", DEFAULT_SNAPSHOT),
                      security=security_from_env())
