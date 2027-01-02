"""One ASGI guard in front of everything: Host, Origin, token, body size, response headers, safe errors."""

from __future__ import annotations

import logging
from collections.abc import Callable

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import Response

from .audit import describe
from .principals import Principals

log = logging.getLogger(__name__)

MAX_JSON_BYTES = 64 * 1024
MAX_FILES = 20
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; "
    "form-action 'self'; frame-ancestors 'none'",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}


class Guard:
    def __init__(
        self, app, principals: Principals, ports: list[int], max_upload_mb: int, respond: Callable[[int, str], Response]
    ):
        """`respond(status, detail)` builds an error reply; passed in because the API package imports this module."""
        self.app = app
        self.principals = principals
        self.respond = respond
        self.hosts = {f"{name}:{port}" for name in ("127.0.0.1", "localhost") for port in ports}
        self.origins = {f"http://{host}" for host in self.hosts}
        self.max_upload_bytes = (MAX_FILES * max_upload_mb + 1) * 1024 * 1024

    async def __call__(self, scope, receive, send):
        if scope["type"] == "lifespan":
            return await self.app(scope, receive, send)
        if scope["type"] != "http":  # there are no WebSocket routes
            return await send({"type": "websocket.close", "code": 1008})
        started = False

        async def send_with_headers(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
                if scope["path"].startswith("/api"):
                    headers["Cache-Control"] = "no-store"
            await send(message)

        limit = self.max_upload_bytes if scope["path"] == "/api/documents" else MAX_JSON_BYTES
        refusal = self._refuse(scope, limit)
        if refusal:
            return await self.respond(*refusal)(scope, receive, send_with_headers)
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "The request is too large")
            return message

        try:
            await self.app(scope, limited_receive, send_with_headers)
        except Exception as exc:
            log.error("request failed: %s", describe(exc))
            if not started:
                await self.respond(500, "Internal error")(scope, receive, send_with_headers)

    def _refuse(self, scope, limit: int) -> tuple[int, str] | None:
        headers = Headers(scope=scope)
        if len(hosts := headers.getlist("host")) != 1 or hosts[0].lower() not in self.hosts:
            return 400, "Unknown host"
        if scope["method"] not in ("GET", "HEAD", "OPTIONS"):
            if any(origin not in self.origins for origin in headers.getlist("origin")):
                return 403, "Cross-origin request refused"
        path = scope["path"]
        if (path == "/api" or path.startswith("/api/")) and path != "/api/health":
            principal = self.principals.authenticate(headers.get("x-graphrag-token", ""))
            if principal is None:
                return 401, "Missing or invalid token"
            scope.setdefault("state", {})["principal"] = principal
        length = headers.get("content-length", "0")
        if not length.isdecimal() or int(length) > limit:
            return 413, "The request is too large"
        return None
