"""Read-only asynchronous HTTP client for the existing PhoneBox Agent API."""

from __future__ import annotations

import ipaddress
import json
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from laptop.integrations.phonebox.exceptions import (
    PhoneBoxPayloadError,
    PhoneBoxSecurityError,
    PhoneBoxUnavailableError,
)
from laptop.integrations.phonebox.mapper import map_state_to_snapshot
from laptop.integrations.phonebox.models import (
    PhoneBoxProcessDetail,
    PhoneBoxProcessGroup,
    PhoneBoxStateResponse,
    TelemetrySnapshot,
)

ALLOWED_GET_PATHS: frozenset[str] = frozenset(
    {
        "/api/state",
        "/api/procs",
        "/api/procs/detail",
    }
)


def validate_loopback_url(url: str) -> str:
    """Validate that url is an HTTP(S) loopback URL with no credentials or path."""
    if not isinstance(url, str) or not url.strip():
        raise PhoneBoxSecurityError("PhoneBox base_url must be a non-empty string")
    parsed = urlparse(url.strip())
    if parsed.scheme not in ("http", "https"):
        raise PhoneBoxSecurityError(f"Unsupported URL scheme: {parsed.scheme!r}")
    if parsed.username or parsed.password:
        raise PhoneBoxSecurityError("Credentials are not permitted in PhoneBox base_url")
    if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise PhoneBoxSecurityError("PhoneBox base_url must not contain path, query, or fragment")

    host = parsed.hostname
    if not host:
        raise PhoneBoxSecurityError("PhoneBox base_url missing hostname")

    if host != "localhost":
        try:
            addr = ipaddress.ip_address(host)
        except ValueError as exc:
            raise PhoneBoxSecurityError(
                f"Non-loopback hostname rejected for PhoneBox: {host!r}"
            ) from exc
        if not addr.is_loopback:
            raise PhoneBoxSecurityError(f"Non-loopback IP address rejected for PhoneBox: {host!r}")

    return url.strip().rstrip("/")


class PhoneBoxClient:
    """Read-only async HTTP client for PhoneBox's local telemetry endpoints."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8765",
        timeout_seconds: float = 3.0,
        snapshot_max_age_seconds: int = 5,
        max_response_bytes: int = 1048576,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = validate_loopback_url(base_url)
        self._timeout = timeout_seconds
        self._max_age_seconds = snapshot_max_age_seconds
        self._max_response_bytes = max_response_bytes
        self._transport = transport

    @property
    def base_url(self) -> str:
        return self._base_url

    @property
    def timeout_seconds(self) -> float:
        return self._timeout

    async def _get_json(self, path: str, params: dict[str, str | int] | None = None) -> Any:
        if path not in ALLOWED_GET_PATHS:
            raise PhoneBoxSecurityError(f"Forbidden PhoneBox endpoint: {path!r}")

        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            try:
                response = await client.get(path, params=params)
            except httpx.TimeoutException as exc:
                raise PhoneBoxUnavailableError(
                    f"PhoneBox request timed out for {path}: {exc}"
                ) from exc
            except httpx.RequestError as exc:
                raise PhoneBoxUnavailableError(
                    f"PhoneBox connection failed for {path}: {exc}"
                ) from exc

        if 300 <= response.status_code < 400:
            raise PhoneBoxSecurityError(
                f"PhoneBox redirect rejected (status={response.status_code})"
            )
        if response.status_code >= 400:
            raise PhoneBoxUnavailableError(
                f"PhoneBox returned HTTP {response.status_code} for {path}"
            )

        content_length = response.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._max_response_bytes:
                    raise PhoneBoxPayloadError("PhoneBox response exceeds max_response_bytes")
            except ValueError:
                pass

        if len(response.content) > self._max_response_bytes:
            raise PhoneBoxPayloadError("PhoneBox response exceeds max_response_bytes")

        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise PhoneBoxPayloadError(f"Malformed JSON from PhoneBox {path}: {exc}") from exc

    async def get_state(self) -> PhoneBoxStateResponse:
        """Fetch raw `/api/state` payload from PhoneBox."""
        data = await self._get_json("/api/state")
        if not isinstance(data, dict):
            raise PhoneBoxPayloadError("Expected JSON object from /api/state")
        try:
            return PhoneBoxStateResponse.model_validate(data)
        except ValidationError as exc:
            raise PhoneBoxPayloadError(f"Invalid /api/state schema: {exc}") from exc

    async def get_telemetry_snapshot(self) -> TelemetrySnapshot:
        """Fetch `/api/state` and normalize into MotoPilot TelemetrySnapshot."""
        state = await self.get_state()
        return map_state_to_snapshot(state, max_age_seconds=self._max_age_seconds)

    async def get_processes(self, limit: int = 40) -> list[PhoneBoxProcessGroup]:
        """Fetch bounded process groups from `/api/procs`."""
        if limit <= 0 or limit > 200:
            raise ValueError("limit must be between 1 and 200")
        data = await self._get_json("/api/procs", params={"top": limit})
        items = (
            data.get("groups", data.get("procs", [])) if isinstance(data, dict) else data
        )
        if not isinstance(items, list):
            raise PhoneBoxPayloadError("Expected process list from /api/procs")
        try:
            return [PhoneBoxProcessGroup.model_validate(item) for item in items[:limit]]
        except ValidationError as exc:
            raise PhoneBoxPayloadError(f"Invalid /api/procs item: {exc}") from exc

    async def get_process_detail(self, name: str) -> list[PhoneBoxProcessDetail]:
        """Fetch process details for a named group from `/api/procs/detail`."""
        cleaned = name.strip()
        if not cleaned or len(cleaned) > 128:
            raise ValueError("Process name must be 1-128 non-whitespace characters")
        data = await self._get_json("/api/procs/detail", params={"name": cleaned})
        items = data.get("procs", data.get("details", [])) if isinstance(data, dict) else data
        if not isinstance(items, list):
            raise PhoneBoxPayloadError("Expected process detail list from /api/procs/detail")
        try:
            return [PhoneBoxProcessDetail.model_validate(item) for item in items]
        except ValidationError as exc:
            raise PhoneBoxPayloadError(f"Invalid /api/procs/detail item: {exc}") from exc

    async def health_check(self) -> bool:
        """Return True if PhoneBox responds to `/api/state` with valid JSON."""
        try:
            await self.get_state()
            return True
        except (PhoneBoxUnavailableError, PhoneBoxPayloadError, PhoneBoxSecurityError):
            return False
