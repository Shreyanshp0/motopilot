"""Read-only async HTTP client for the Android Mobile Worker over ADB forwarding."""

from __future__ import annotations

import ipaddress
import json
from typing import Any
from urllib.parse import urlparse

import httpx
from pydantic import ValidationError

from laptop.integrations.mobile_worker.exceptions import (
    MobileWorkerAuthError,
    MobileWorkerPayloadError,
    MobileWorkerSecurityError,
    MobileWorkerUnavailableError,
)
from laptop.integrations.mobile_worker.models import (
    MobileCapabilitiesResponse,
    MobileDeviceStatusResponse,
    MobileHealthResponse,
)

ALLOWED_MOBILE_GET_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/capabilities",
        "/device/status",
    }
)


def validate_mobile_loopback_url(url: str) -> str:
    """Validate that url is a loopback HTTP URL without credentials, path, query, or fragment."""
    if not isinstance(url, str) or not url.strip():
        raise MobileWorkerSecurityError("mobile_worker.base_url must be a non-empty string")
    parsed = urlparse(url.strip())
    if parsed.scheme != "http":
        raise MobileWorkerSecurityError(
            f"Unsupported URL scheme for mobile_worker: {parsed.scheme!r}"
        )
    if parsed.username or parsed.password:
        raise MobileWorkerSecurityError("Credentials are not permitted in mobile_worker.base_url")
    if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise MobileWorkerSecurityError(
            "mobile_worker.base_url must not contain path, query, or fragment"
        )

    host = parsed.hostname
    if not host:
        raise MobileWorkerSecurityError("mobile_worker.base_url missing hostname")

    if host != "localhost":
        try:
            addr = ipaddress.ip_address(host)
        except ValueError as exc:
            raise MobileWorkerSecurityError(
                f"Non-loopback hostname rejected for mobile_worker: {host!r}"
            ) from exc
        if not addr.is_loopback:
            raise MobileWorkerSecurityError(
                f"Non-loopback IP address rejected for mobile_worker: {host!r}"
            )

    return url.strip().rstrip("/")


class MobileWorkerClient:
    """Read-only async HTTPX client for the Termux Android Mobile Worker."""

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:8787",
        token: str | None = None,
        timeout_seconds: float = 5.0,
        max_response_bytes: int = 1048576,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = validate_mobile_loopback_url(base_url)
        self._token = token
        self._timeout = timeout_seconds
        self._max_response_bytes = max_response_bytes
        self._transport = transport

    @property
    def base_url(self) -> str:
        return self._base_url

    async def _get_json(self, path: str, *, require_auth: bool) -> Any:
        if path not in ALLOWED_MOBILE_GET_PATHS:
            raise MobileWorkerSecurityError(f"Forbidden mobile worker endpoint: {path!r}")

        headers: dict[str, str] = {}
        if require_auth:
            if not self._token:
                raise MobileWorkerAuthError("MOTOPILOT_MOBILE_TOKEN is not configured")
            headers["X-MotoPilot-Token"] = self._token

        async with httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            follow_redirects=False,
            transport=self._transport,
        ) as client:
            try:
                response = await client.get(path, headers=headers)
            except httpx.TimeoutException as exc:
                raise MobileWorkerUnavailableError(
                    f"Android mobile worker timed out on {path}"
                ) from exc
            except httpx.RequestError as exc:
                raise MobileWorkerUnavailableError(
                    f"Android mobile worker unreachable on {path}"
                ) from exc

        if 300 <= response.status_code < 400:
            raise MobileWorkerSecurityError(
                f"Android mobile worker redirect rejected (status={response.status_code})"
            )
        if response.status_code in (401, 403):
            raise MobileWorkerAuthError(
                f"Android mobile worker rejected authentication (status={response.status_code})"
            )
        if response.status_code >= 400:
            raise MobileWorkerUnavailableError(
                f"Android mobile worker returned HTTP {response.status_code} on {path}"
            )

        content_length = response.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > self._max_response_bytes:
                    raise MobileWorkerPayloadError(
                        "Android mobile worker response exceeds max_response_bytes"
                    )
            except ValueError:
                pass

        if len(response.content) > self._max_response_bytes:
            raise MobileWorkerPayloadError(
                "Android mobile worker response exceeds max_response_bytes"
            )

        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise MobileWorkerPayloadError(
                f"Malformed JSON from Android mobile worker {path}"
            ) from exc

    async def get_health(self) -> MobileHealthResponse:
        """Fetch unauthenticated `/health` from the Android mobile worker."""
        data = await self._get_json("/health", require_auth=False)
        if not isinstance(data, dict):
            raise MobileWorkerPayloadError("Expected JSON object from /health")
        try:
            return MobileHealthResponse.model_validate(data)
        except ValidationError as exc:
            raise MobileWorkerPayloadError(f"Invalid /health schema: {exc}") from exc

    async def get_capabilities(self) -> MobileCapabilitiesResponse:
        """Fetch authenticated `/capabilities` from the Android mobile worker."""
        data = await self._get_json("/capabilities", require_auth=True)
        if not isinstance(data, dict):
            raise MobileWorkerPayloadError("Expected JSON object from /capabilities")
        try:
            return MobileCapabilitiesResponse.model_validate(data)
        except ValidationError as exc:
            raise MobileWorkerPayloadError(f"Invalid /capabilities schema: {exc}") from exc

    async def get_device_status(self) -> MobileDeviceStatusResponse:
        """Fetch authenticated `/device/status` from the Android mobile worker."""
        data = await self._get_json("/device/status", require_auth=True)
        if not isinstance(data, dict):
            raise MobileWorkerPayloadError("Expected JSON object from /device/status")
        try:
            return MobileDeviceStatusResponse.model_validate(data)
        except ValidationError as exc:
            raise MobileWorkerPayloadError(f"Invalid /device/status schema: {exc}") from exc
