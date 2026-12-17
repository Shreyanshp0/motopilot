"""Authentication and request size limit middleware."""

from __future__ import annotations

import hmac
import os
from collections.abc import Awaitable, Callable

from fastapi import Request, Response
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware

MAX_REQUEST_BYTES = 65536


class AuthAndSizeMiddleware(BaseHTTPMiddleware):
    """Enforces Bearer token authentication and bounded request body size."""

    def __init__(
        self,
        app: object,
        require_auth: bool = True,
        api_token: str | None = None,
        max_body_bytes: int = MAX_REQUEST_BYTES,
    ) -> None:
        super().__init__(app)  # type: ignore[arg-type]
        self._require_auth = require_auth
        self._api_token = api_token or os.environ.get("MOTOPILOT_API_TOKEN", "")
        self._max_body_bytes = max_body_bytes

    async def dispatch(
        self, request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._max_body_bytes:
                    return JSONResponse(
                        status_code=413,
                        content={"detail": "Request payload too large"},
                    )
            except ValueError:
                return JSONResponse(status_code=400, content={"detail": "Invalid Content-Length"})

        if self._require_auth and request.url.path != "/health":
            if not self._api_token:
                return JSONResponse(
                    status_code=503,
                    content={"detail": "Server authentication token not configured"},
                )
            auth_header = request.headers.get("authorization", "")
            prefix = "Bearer "
            if not auth_header.startswith(prefix):
                return JSONResponse(status_code=401, content={"detail": "Missing Bearer token"})
            provided = auth_header[len(prefix) :]
            if not hmac.compare_digest(provided, self._api_token):
                return JSONResponse(status_code=403, content={"detail": "Invalid API token"})

        return await call_next(request)
