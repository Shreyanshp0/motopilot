"""API integration tests for `/objectives` endpoints."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient

from laptop.api.app import create_app
from laptop.api.dependencies import build_container


class TestObjectiveAPI(unittest.TestCase):
    def _client(self, db_path: Path) -> tuple[TestClient, Any]:
        container = build_container(config_dir=Path("configs"), db_path=db_path)
        app = create_app(api_token="obj-secret", container=container)
        return TestClient(app), container

    def test_objective_api_lifecycle_auth_and_restart_recovery(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "obj_api.db"
            headers = {"Authorization": "Bearer obj-secret"}
            client, container = self._client(db_path)
            try:
                # Auth required
                self.assertEqual(client.get("/objectives").status_code, 401)

                # Invalid UUID -> 422, missing UUID -> 404
                self.assertEqual(
                    client.get("/objectives/not-a-uuid", headers=headers).status_code, 422
                )
                self.assertEqual(
                    client.get(f"/objectives/{uuid4()}", headers=headers).status_code, 404
                )

                # Create objective
                res = client.post(
                    "/objectives",
                    headers=headers,
                    json={
                        "title": "Diagnose and fix Bluetooth",
                        "description": "Full check",
                        "priority": "high",
                    },
                )
                self.assertEqual(res.status_code, 201)
                obj_id = res.json()["id"]
                self.assertEqual(res.json()["status"], "pending")

                # Patch metadata
                patched = client.patch(
                    f"/objectives/{obj_id}",
                    headers=headers,
                    json={"title": "Diagnose Bluetooth v2"},
                )
                self.assertEqual(patched.status_code, 200)
                self.assertEqual(patched.json()["title"], "Diagnose Bluetooth v2")

                # Create a task and attach it
                t_res = client.post(
                    "/tasks",
                    headers=headers,
                    json={
                        "request_id": "obj-task-1",
                        "intent": "check_os_info",
                        "requested_autonomy": "diagnose_only",
                    },
                )
                self.assertEqual(t_res.status_code, 201)
                task_id = t_res.json()["task_id"]

                att = client.post(f"/objectives/{obj_id}/tasks/{task_id}", headers=headers)
                self.assertEqual(att.status_code, 200)
                self.assertEqual(att.json()["task_order"], 1)

                # Duplicate attach -> 409
                dup = client.post(f"/objectives/{obj_id}/tasks/{task_id}", headers=headers)
                self.assertEqual(dup.status_code, 409)

                # Start -> Pause -> Resume
                self.assertEqual(
                    client.post(f"/objectives/{obj_id}/start", headers=headers).json()["status"],
                    "active",
                )
                self.assertEqual(
                    client.post(f"/objectives/{obj_id}/pause", headers=headers).json()["status"],
                    "paused",
                )
                # Cannot start paused objective (must resume) -> 409
                self.assertEqual(
                    client.post(f"/objectives/{obj_id}/start", headers=headers).status_code, 409
                )
            finally:
                container.db.close()

            # Simulate restart: reopen fresh container & TestClient
            client2, container2 = self._client(db_path)
            try:
                got = client2.get(f"/objectives/{obj_id}", headers=headers)
                self.assertEqual(got.status_code, 200)
                self.assertEqual(got.json()["status"], "paused")
                self.assertEqual(got.json()["progress"], 100)

                tasks = client2.get(f"/objectives/{obj_id}/tasks", headers=headers)
                self.assertEqual(tasks.status_code, 200)
                self.assertEqual(len(tasks.json()), 1)

                # Resume then cancel
                resumed = client2.post(f"/objectives/{obj_id}/resume", headers=headers)
                self.assertEqual(resumed.json()["status"], "active")
                cancelled = client2.post(f"/objectives/{obj_id}/cancel", headers=headers)
                self.assertEqual(cancelled.json()["status"], "cancelled")
            finally:
                container2.db.close()


if __name__ == "__main__":
    unittest.main()
