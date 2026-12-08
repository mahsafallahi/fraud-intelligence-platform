"""The security layer as one pure ASGI middleware, shared by the scorer API and /ask (Phase 9).

Order per request: request id -> key check (401/403) -> handler. Default deny: every path
needs a valid key except the routes declared open (/health, for the container health check).
The middleware writes the request's single log line; the app adds its own fields to
scope["state"]["log"] (request.state.log inside FastAPI).
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from starlette.datastructures import MutableHeaders

from src.security.clock import SystemClock
from src.security.keys import KeyStore


@dataclass(frozen=True)
class Route:
    scope: str | None                       # required key scope; None = open (no key needed)


@dataclass
class SecurityConfig:
    keys: KeyStore
    routes: dict[str, Route]                # path -> Route (exact match)
    log: Callable[[dict], None]
    clock: object = field(default_factory=SystemClock)

    def route(self, path: str) -> Route | None:
        return self.routes.get(path)


def error_body(code: str, detail=None) -> bytes:
    body = {"code": code}
    if detail is not None:
        body["detail"] = detail
    return json.dumps(body, separators=(",", ":")).encode("utf-8")


async def send_error(send, status: int, code: str, headers: dict | None = None) -> None:
    body = error_body(code)
    raw = [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
    raw += [(k.lower().encode(), str(v).encode()) for k, v in (headers or {}).items()]
    await send({"type": "http.response.start", "status": status, "headers": raw})
    await send({"type": "http.response.body", "body": body})


def _header(scope, name: bytes) -> str | None:
    for k, v in scope.get("headers", []):
        if k.lower() == name:
            return v.decode("latin-1")
    return None


class SecurityMiddleware:
    def __init__(self, app, config: SecurityConfig):
        self.app, self.config = app, config

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        cfg = self.config
        start = time.perf_counter()
        state = scope.setdefault("state", {})
        request_id = str(uuid.uuid4())             # server-side only; a client-supplied id is ignored
        state["request_id"], state["log"] = request_id, {}
        path = scope["path"]
        route = cfg.route(path)
        event = {"event": "request", "request_id": request_id, "method": scope["method"],
                 "path": path if route is not None else "<other>"}
        extra_headers = {"X-Request-ID": request_id}
        status_box = {}

        async def send_wrapped(message):
            if message["type"] == "http.response.start":
                status_box["status"] = message["status"]
                headers = MutableHeaders(scope=message)
                for k, v in extra_headers.items():
                    headers[k] = str(v)
            await send(message)

        try:
            if route is None or route.scope is not None:
                auth = cfg.keys.check(_header(scope, b"authorization"))
                event["auth"] = auth.reason
                if auth.key_id is not None:
                    event["key_id"] = auth.key_id
                if not auth.ok:
                    event["error"] = "invalid_api_key"
                    return await send_error(send_wrapped, 401, "invalid_api_key",
                                            {"WWW-Authenticate": "Bearer"})
                event["tier"] = auth.tier
                state["tier"], state["key_id"] = auth.tier, auth.key_id
                if route is not None and route.scope not in auth.scopes:
                    event["scope"] = route.scope
                    event["error"] = "insufficient_scope"
                    return await send_error(send_wrapped, 403, "insufficient_scope")
            await self.app(scope, receive, send_wrapped)
        finally:
            event["status"] = status_box.get("status", 500)
            event["latency_ms"] = round(1000 * (time.perf_counter() - start), 2)
            event.update(state.get("log", {}))
            cfg.log(event)
