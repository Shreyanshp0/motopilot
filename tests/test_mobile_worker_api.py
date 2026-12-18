"""API integration tests for read-only `/mobile/*` endpoints."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from laptop.api.app import create_app
from laptop.api.dependencies import build_container
from laptop.integrations.mobile_worker import MobileWorkerClient


class TestMobileWorkerAPI(unittest.TestCase):
    def _make_app(self, tmpdir: str, mobile_client: MobileWorkerClient | None) -> tuple[Any, Any]:
        container = build_container(
            config_dir=Path("configs"),
            db_path=Path(tmpdir) / "mob_api.db",
        )
        container.mobile_worker_client = mobile_client
        app = create_app(api_token="fedora-secret", container=container)
        return TestClient(app), container

    def test_mobile_endpoints_when_disabled(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            client, container = self._make_app(tmpdir, None)
            headers = {"Authorization": "Bearer fedora-secret"}
            try:
                for path in ("/mobile/health", "/mobile/capabilities", "/mobile/device/status"):
                    res = client.get(path, headers=headers)
                    self.assertEqual(res.status_code, 503)
                    self.assertIn("disabled", res.json()["detail"].lower())
            finally:
                container.db.close()

    def test_mobile_endpoints_when_disconnected(self) -> None:
        def _refuse(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=req)

        mw = MobileWorkerClient(
            token="mob-secret",
            transport=httpx.MockTransport(_refuse),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            client, container = self._make_app(tmpdir, mw)
            headers = {"Authorization": "Bearer fedora-secret"}
            try:
                for path in ("/mobile/health", "/mobile/capabilities", "/mobile/device/status"):
                    res = client.get(path, headers=headers)
                    self.assertEqual(res.status_code, 503)
                    self.assertNotIn("mob-secret", res.text)
            finally:
                container.db.close()

    def test_mobile_endpoints_when_connected(self) -> None:
        def _handler(req: httpx.Request) -> httpx.Response:
            if req.url.path == "/health":
                return httpx.Response(200, json={"status": "ok", "version": "0.1.0"})
            if req.url.path == "/capabilities":
                return httpx.Response(
                    200,
                    json={
                        "worker": "android_mobile",
                        "capabilities": ["device.health", "device.battery"],
                        "architecture": "aarch64",
                    },
                )
            return httpx.Response(
                200,
                json={
                    "device": "moto g(9) power",
                    "android": "11",
                    "memory": {"total_bytes": 3800000000, "available_bytes": 1600000000},
                    "storage": {"total_bytes": 64000000000, "free_bytes": 25000000000},
                    "battery": {"health": "good", "status": "discharging", "percentage": 72},
                },
            )

        mw = MobileWorkerClient(
            token="mob-secret",
            transport=httpx.MockTransport(_handler),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            client, container = self._make_app(tmpdir, mw)
            headers = {"Authorization": "Bearer fedora-secret"}
            try:
                # Fedora auth middleware still enforced
                self.assertEqual(client.get("/mobile/health").status_code, 401)

                h = client.get("/mobile/health", headers=headers)
                self.assertEqual(h.status_code, 200)
                self.assertEqual(h.json()["status"], "ok")

                c = client.get("/mobile/capabilities", headers=headers)
                self.assertEqual(c.status_code, 200)
                self.assertEqual(c.json()["worker"], "android_mobile")

                d = client.get("/mobile/device/status", headers=headers)
                self.assertEqual(d.status_code, 200)
                self.assertEqual(d.json()["model"], "moto g(9) power")
                self.assertEqual(d.json()["android_version"], "11")
                self.assertEqual(d.json()["battery"]["percentage"], 72)
                self.assertNotIn("mob-secret", d.text)
            finally:
                container.db.close()


if __name__ == "__main__":
    unittest.main()
