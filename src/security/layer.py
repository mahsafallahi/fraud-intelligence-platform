"""The security layer as one pure ASGI middleware, shared by the scorer API and /ask (Phase 9).

Order per request: request id -> per-address 401 budget (429) -> key check (401/403) ->
rate limit and daily quota (429) -> content type (415) and body size (413) -> handler.
The body of a limited route is read here, counted while reading (chunked bodies too), and
handed to the app from memory; the app never sees a body over the limit. Default deny: every path
needs a valid key except the routes declared open (/health, for the container health check).
The middleware writes the request's single log line through the config's logger (an
allow-list, src/security/logs.py); the app adds its own fields to scope["state"]["log"]
(request.state.log inside FastAPI).
"""

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

from starlette.datastructures import MutableHeaders

from src.security.clock import SystemClock
from src.security.keys import KeyStore
from src.security.ratelimit import Limit, RateLimiter

UNAUTH_LIMIT = Limit(rate=30 / 60, burst=30)          # failed key checks per client address


@dataclass(frozen=True)
class Route:
    scope: str | None                       # required key scope; None = open (no key needed)
    per_key: Limit | None = None            # token bucket per (key, route)
    daily: int = 0                          # quota per (key, route) and UTC day
    global_: Limit | None = None            # token bucket per route, all keys together
    body_limit: int | None = None           # POST body bytes; also requires application/json
    tiers: tuple | None = None              # key tiers allowed on this route (None = any)


@dataclass
class SecurityConfig:
    keys: KeyStore
    routes: dict[str, Route]                # path -> Route (exact match)
    log: Callable[[dict], None]
    clock: object = field(default_factory=SystemClock)
    limiter: RateLimiter | None = None

    def __post_init__(self):
        if self.limiter is None:
            self.limiter = RateLimiter(self.clock)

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


async def _read_limited(scope, receive, limit: int) -> bytes | None:
    """The whole body, or None as soon as it is longer than `limit` (declared or counted)."""
    declared = _header(scope, b"content-length")
    if declared is not None:
        try:
            if int(declared) > limit:
                return None
        except ValueError:
            return None
    chunks, size = [], 0
    while True:
        message = await receive()
        if message["type"] == "http.disconnect":
            break
        chunk = message.get("body", b"")
        size += len(chunk)
        if size > limit:
            return None
        chunks.append(chunk)
        if not message.get("more_body", False):
            break
    return b"".join(chunks)


def _replay(body: bytes):
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}
    return receive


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
                address = (scope.get("client") or ("?",))[0]      # memory only, never logged
                if cfg.limiter.address_blocked(address, UNAUTH_LIMIT):
                    event["rate"] = event["error"] = "rate_limited"
                    return await send_error(send_wrapped, 429, "rate_limited", {"Retry-After": 60})
                auth = cfg.keys.check(_header(scope, b"authorization"))
                event["auth"] = auth.reason
                if auth.key_id is not None:
                    event["key_id"] = auth.key_id
                if not auth.ok:
                    cfg.limiter.address_failed(address, UNAUTH_LIMIT)
                    event["error"] = "invalid_api_key"
                    return await send_error(send_wrapped, 401, "invalid_api_key",
                                            {"WWW-Authenticate": "Bearer"})
                event["tier"] = auth.tier
                state["tier"], state["key_id"] = auth.tier, auth.key_id
                if route is not None and (route.scope not in auth.scopes
                                          or (route.tiers is not None and auth.tier not in route.tiers)):
                    event["scope"] = route.scope
                    event["error"] = "insufficient_scope"
                    return await send_error(send_wrapped, 403, "insufficient_scope")
                if route is not None and route.per_key is not None:
                    d = cfg.limiter.check(auth.key_id, path, route.per_key, route.daily, route.global_)
                    extra_headers.update(d.headers)
                    event["rate"] = "ok" if d.ok else d.code
                    if not d.ok:
                        event["error"] = d.code
                        return await send_error(send_wrapped, 429, d.code, {"Retry-After": d.retry_after})
            if route is not None and route.body_limit is not None and scope["method"] == "POST":
                ctype = (_header(scope, b"content-type") or "").split(";")[0].strip().lower()
                if ctype != "application/json":
                    event["error"] = "unsupported_media_type"
                    return await send_error(send_wrapped, 415, "unsupported_media_type")
                body = await _read_limited(scope, receive, route.body_limit)
                if body is None:
                    event["error"] = "payload_too_large"
                    return await send_error(send_wrapped, 413, "payload_too_large")
                receive = _replay(body)
            await self.app(scope, receive, send_wrapped)
        finally:
            event["status"] = status_box.get("status", 500)
            event["latency_ms"] = round(1000 * (time.perf_counter() - start), 2)
            event.update(state.get("log", {}))
            cfg.log(event)
