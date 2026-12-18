"""Unit tests for the Android Mobile Worker async HTTP client."""

from __future__ import annotations

import asyncio
import unittest
from typing import Any

import httpx

from laptop.integrations.mobile_worker import (
    MobileWorkerAuthError,
    MobileWorkerClient,
    MobileWorkerPayloadError,
    MobileWorkerSecurityError,
    MobileWorkerUnavailableError,
    validate_mobile_loopback_url,
)


def _mock_transport(handler: Any) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


class TestMobileWorkerClient(unittest.TestCase):
    def test_loopback_url_validation(self) -> None:
        self.assertEqual(
            validate_mobile_loopback_url("http://127.0.0.1:8787/"),
            "http://127.0.0.1:8787",
        )
        self.assertEqual(
            validate_mobile_loopback_url("http://localhost:8787"),
            "http://localhost:8787",
        )
        for bad in (
            "https://127.0.0.1:8787",
            "http://192.168.1.50:8787",
            "http://100.64.0.1:8787",
            "http://moto.local:8787",
            "http://user:pass@127.0.0.1:8787",
            "http://127.0.0.1:8787/health",
            "http://127.0.0.1:8787?foo=1",
        ):
            with self.assertRaises(MobileWorkerSecurityError):
                validate_mobile_loopback_url(bad)

    def test_health_capabilities_and_device_status(self) -> None:
        seen_headers: dict[str, dict[str, str]] = {}

        def _handler(req: httpx.Request) -> httpx.Response:
            seen_headers[req.url.path] = dict(req.headers)
            if req.url.path == "/health":
                return httpx.Response(
                    200,
                    json={"status": "ok", "name": "MotoPilot Mobile Worker", "version": "0.1.0"},
                )
            if req.url.path == "/capabilities":
                return httpx.Response(
                    200,
                    json={
                        "worker": "android_mobile",
                        "version": "0.1.0",
                        "capabilities": ["device.health", "device.battery"],
                        "architecture": "aarch64",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "model": "Moto G9 Power",
                    "android_version": "11",
                    "memory": {"total_bytes": 3800000000, "available_bytes": 1500000000},
                    "storage": {"total_bytes": 64000000000, "free_bytes": 20000000000},
                    "battery": {"health": "good", "status": "charging", "percentage": 85},
                },
            )

        client = MobileWorkerClient(
            token="secret-mob-tok",
            transport=_mock_transport(_handler),
        )
        health = asyncio.run(client.get_health())
        self.assertEqual(health.status, "ok")
        self.assertNotIn("x-motopilot-token", seen_headers["/health"])

        caps = asyncio.run(client.get_capabilities())
        self.assertEqual(caps.worker, "android_mobile")
        self.assertEqual(seen_headers["/capabilities"]["x-motopilot-token"], "secret-mob-tok")

        status = asyncio.run(client.get_device_status())
        self.assertEqual(status.model, "Moto G9 Power")
        self.assertEqual(status.battery.percentage, 85)
        self.assertEqual(status.memory.total_bytes, 3800000000)

        # Live Android payload uses `device` and `android`
        live_client = MobileWorkerClient(
            token="secret-mob-tok",
            transport=_mock_transport(
                lambda _r: httpx.Response(
                    200,
                    json={
                        "device": "moto g(9) power",
                        "android": "11",
                        "memory": {"total_bytes": 3800000000},
                    },
                )
            ),
        )
        live_status = asyncio.run(live_client.get_device_status())
        self.assertEqual(live_status.model, "moto g(9) power")
        self.assertEqual(live_status.android_version, "11")

    def test_auth_errors_and_missing_token(self) -> None:
        c_no_tok = MobileWorkerClient(
            token=None,
            transport=_mock_transport(lambda _r: httpx.Response(200, json={})),
        )
        with self.assertRaises(MobileWorkerAuthError):
            asyncio.run(c_no_tok.get_capabilities())

        c_401 = MobileWorkerClient(
            token="bad",
            transport=_mock_transport(lambda _r: httpx.Response(401)),
        )
        with self.assertRaises(MobileWorkerAuthError):
            asyncio.run(c_401.get_device_status())

    def test_network_payload_and_security_failures(self) -> None:
        # Connection refused
        def _refuse(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=req)

        with self.assertRaises(MobileWorkerUnavailableError):
            asyncio.run(MobileWorkerClient(transport=_mock_transport(_refuse)).get_health())

        # Timeout
        def _timeout(req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timeout", request=req)

        with self.assertRaises(MobileWorkerUnavailableError):
            asyncio.run(MobileWorkerClient(transport=_mock_transport(_timeout)).get_health())

        # Malformed JSON
        with self.assertRaises(MobileWorkerPayloadError):
            asyncio.run(
                MobileWorkerClient(
                    transport=_mock_transport(lambda _r: httpx.Response(200, content=b"{bad"))
                ).get_health()
            )

        # Invalid Pydantic response (missing required `status`)
        with self.assertRaises(MobileWorkerPayloadError):
            asyncio.run(
                MobileWorkerClient(
                    transport=_mock_transport(lambda _r: httpx.Response(200, json={"name": "x"}))
                ).get_health()
            )

        # Oversized response
        with self.assertRaises(MobileWorkerPayloadError):
            asyncio.run(
                MobileWorkerClient(
                    max_response_bytes=10,
                    transport=_mock_transport(
                        lambda _r: httpx.Response(200, json={"status": "ok", "extra": "x" * 100})
                    ),
                ).get_health()
            )

        # Redirect rejection
        with self.assertRaises(MobileWorkerSecurityError):
            asyncio.run(
                MobileWorkerClient(
                    transport=_mock_transport(
                        lambda _r: httpx.Response(302, headers={"Location": "http://192.168.1.1/"})
                    )
                ).get_health()
            )

        # Forbidden endpoint
        with self.assertRaises(MobileWorkerSecurityError):
            asyncio.run(
                MobileWorkerClient(
                    token="t",
                    transport=_mock_transport(lambda _r: httpx.Response(200, json={})),
                )._get_json("/ai/chat", require_auth=True)
            )


if __name__ == "__main__":
    unittest.main()
