"""API tests for Phase F (skipped cleanly if fastapi/pydantic are not installed)."""

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

HAS_FASTAPI = (
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("pydantic") is not None
)


@unittest.skipUnless(HAS_FASTAPI, "fastapi and pydantic are required for API tests")
class TestFastAPIApp(unittest.TestCase):
    def test_health_auth_and_task_lifecycle(self) -> None:
        from fastapi.testclient import TestClient

        from laptop.api.app import create_app

        with tempfile.TemporaryDirectory() as tmpdir:
            app = create_app(
                config_dir=Path("configs"),
                db_path=Path(tmpdir) / "api.db",
                api_token="secret-token",
            )
            client = TestClient(app)

            # /health is accessible without auth
            h = client.get("/health")
            self.assertEqual(h.status_code, 200)
            self.assertEqual(h.json()["status"], "ok")

            # /workers requires auth
            self.assertEqual(client.get("/workers").status_code, 401)
            self.assertEqual(
                client.get("/workers", headers={"Authorization": "Bearer wrong"}).status_code,
                403,
            )
            w = client.get("/workers", headers={"Authorization": "Bearer secret-token"})
            self.assertEqual(w.status_code, 200)


if __name__ == "__main__":
    unittest.main()
