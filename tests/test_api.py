"""API integration tests for Phase 4."""

from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.core.operation_models import OperationDefinition
from laptop.security.permissions import PermissionLevel
from laptop.workers.base import BaseWorker

HAS_FASTAPI = (
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("pydantic") is not None
)


class _IntegrationWorker(BaseWorker):
    name = "integration"
    description = "Mock worker for API integration tests"

    def supported_intents(self) -> tuple[str, ...]:
        return ("int_read", "int_approve")

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        return dict(parameters)

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        return [DiagnosticFinding(component="int", status="ok", summary="ok")]

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        if task.request.intent == "int_read":
            return [
                ProposedAction(
                    action_id=f"{task.task_id}-r",
                    worker_name=self.name,
                    operation_name="int.echo",
                    description="Read echo",
                    permission_level=PermissionLevel.READ_ONLY,
                    argv=(sys.executable, "-c", "print('api-ok')"),
                )
            ]
        return [
            ProposedAction(
                action_id=f"{task.task_id}-m",
                worker_name=self.name,
                operation_name="int.mod",
                description="Needs approval",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                argv=(sys.executable, "-c", "print('api-approved')"),
            )
        ]

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        raise AssertionError("Direct execution disallowed")

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        return VerificationResult(verified=all(r.success for r in results), summary="Verified")


@unittest.skipUnless(HAS_FASTAPI, "fastapi and pydantic are required for API tests")
class TestFastAPIApp(unittest.TestCase):
    def _make_client(self, tmpdir: str) -> tuple[Any, Any]:
        from fastapi.testclient import TestClient

        from laptop.api.app import create_app
        from laptop.api.dependencies import build_container

        container = build_container(
            config_dir=Path("configs"),
            db_path=Path(tmpdir) / "api.db",
        )
        # Re-create an unfrozen registry? No: register integration ops on a fresh container
        # or test via build_container's existing setup + an extra test container.
        app = create_app(
            config_dir=Path("configs"),
            db_path=Path(tmpdir) / "api.db",
            api_token="secret-token",
            container=container,
        )
        return TestClient(app), container

    def _make_integration_client(self, tmpdir: str) -> Any:
        from fastapi.testclient import TestClient

        from laptop.api.app import create_app
        from laptop.api.dependencies import AppContainer
        from laptop.core.config import load_app_config
        from laptop.core.execution_service import ExecutionService
        from laptop.core.operation_registry import OperationRegistry
        from laptop.core.orchestrator import Orchestrator
        from laptop.core.policy_engine import PolicyEngine
        from laptop.core.task_service import TaskService
        from laptop.execution.command_runner import CommandRunner
        from laptop.storage.approval_repository import ApprovalRepository
        from laptop.storage.audit_repository import AuditRepository
        from laptop.storage.database import Database
        from laptop.storage.task_repository import TaskRepository
        from laptop.workers.base import WorkerRegistry

        cfg = load_app_config(Path("configs"))
        db = Database(Path(tmpdir) / "int.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db, default_ttl_seconds=120)
        audit_repo = AuditRepository(db)

        op_reg = OperationRegistry()
        op_reg.register(
            OperationDefinition(
                operation_id="int.echo",
                worker="integration",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Read echo",
                command_builder=lambda _p: (sys.executable, "-c", "print('api-ok')"),
            )
        )
        op_reg.register(
            OperationDefinition(
                operation_id="int.mod",
                worker="integration",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                timeout_seconds=5,
                requires_approval=True,
                description="Modify",
                command_builder=lambda _p: (sys.executable, "-c", "print('api-approved')"),
            )
        )
        op_reg.freeze()

        policy = PolicyEngine(cfg.permissions)
        runner = CommandRunner(op_reg)
        exec_svc = ExecutionService(op_reg, policy, runner, approval_repo, audit_repo, task_repo)
        worker_reg = WorkerRegistry()
        worker_reg.register(_IntegrationWorker())
        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        container = AppContainer(
            config=cfg,
            db=db,
            operation_registry=op_reg,
            worker_registry=worker_reg,
            task_repo=task_repo,
            approval_repo=approval_repo,
            audit_repo=audit_repo,
            task_service=task_svc,
            orchestrator=orch,
        )
        app = create_app(api_token="secret-token", container=container)
        return TestClient(app), db

    def test_health_auth_and_oversized_payload(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            client, container = self._make_client(tmpdir)
            try:
                h = client.get("/health")
                self.assertEqual(h.status_code, 200)
                self.assertEqual(h.json()["status"], "ok")
                self.assertEqual(h.json()["workers_registered"], 2)
                self.assertEqual(h.json()["operations_registered"], 12)
                self.assertTrue(container.operation_registry.is_frozen)
                conn = container.worker_registry.get("connectivity")
                self.assertEqual(
                    set(conn.declared_operations()),
                    {
                        op.operation_id
                        for op in container.operation_registry.list_operations(
                            worker="connectivity"
                        )
                    },
                )
                sys_worker = container.worker_registry.get("system")
                self.assertEqual(
                    set(sys_worker.declared_operations()),
                    {
                        op.operation_id
                        for op in container.operation_registry.list_operations(worker="system")
                    },
                )

                self.assertEqual(client.get("/workers").status_code, 401)
                self.assertEqual(
                    client.get("/workers", headers={"Authorization": "Bearer wrong"}).status_code,
                    403,
                )
                w = client.get("/workers", headers={"Authorization": "Bearer secret-token"})
                self.assertEqual(w.status_code, 200)
                worker_ids = {item["worker_id"] for item in w.json()}
                self.assertEqual(worker_ids, {"connectivity", "system"})

                oversized = client.post(
                    "/tasks",
                    headers={
                        "Authorization": "Bearer secret-token",
                        "Content-Type": "application/json",
                    },
                    content="x" * 70000,
                )
                self.assertEqual(oversized.status_code, 413)
            finally:
                container.db.close()

    def test_tasks_approvals_cancel_sse_and_404s(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            client, db = self._make_integration_client(tmpdir)
            headers = {"Authorization": "Bearer secret-token"}
            try:
                # 404 on unknown task & 400 on unknown approval token
                self.assertEqual(client.get("/tasks/missing", headers=headers).status_code, 404)
                self.assertEqual(
                    client.post("/tasks/missing/cancel", headers=headers).status_code, 404
                )
                self.assertEqual(
                    client.post(
                        "/approvals/missing/decision",
                        headers=headers,
                        json={"approved": True},
                    ).status_code,
                    400,
                )

                # Create read-only task + deduplication
                res = client.post(
                    "/tasks",
                    headers=headers,
                    json={
                        "request_id": "api-r1",
                        "intent": "int_read",
                        "requested_autonomy": "diagnose_and_repair",
                    },
                )
                self.assertEqual(res.status_code, 201)
                task_id = res.json()["task_id"]
                self.assertEqual(res.json()["state"], "COMPLETED")

                dup = client.post(
                    "/tasks",
                    headers=headers,
                    json={"request_id": "api-r1", "intent": "int_read"},
                )
                self.assertEqual(dup.status_code, 200)
                self.assertEqual(dup.json()["task_id"], task_id)

                # Retrieve & SSE stream snapshot
                got = client.get(f"/tasks/{task_id}", headers=headers)
                self.assertEqual(got.status_code, 200)
                sse = client.get(f"/tasks/{task_id}/events", headers=headers)
                self.assertEqual(sse.status_code, 200)
                self.assertIn("COMPLETED", sse.text)

                # Approval workflow: create -> list approvals -> approve -> COMPLETED
                app_res = client.post(
                    "/tasks",
                    headers=headers,
                    json={
                        "request_id": "api-a1",
                        "intent": "int_approve",
                        "requested_autonomy": "diagnose_and_repair",
                    },
                )
                self.assertEqual(app_res.status_code, 201)
                app_task_id = app_res.json()["task_id"]
                self.assertEqual(app_res.json()["state"], "AWAITING_APPROVAL")

                approvals = client.get(f"/tasks/{app_task_id}/approvals", headers=headers).json()
                self.assertEqual(len(approvals), 1)
                token_id = approvals[0]["token_id"]

                dec = client.post(
                    f"/approvals/{token_id}/decision",
                    headers=headers,
                    json={"approved": True, "decided_by": "tester"},
                )
                self.assertEqual(dec.status_code, 200)
                self.assertEqual(dec.json()["state"], "COMPLETED")

                # Cancel workflow on another awaiting task
                c_res = client.post(
                    "/tasks",
                    headers=headers,
                    json={
                        "request_id": "api-c1",
                        "intent": "int_approve",
                        "requested_autonomy": "diagnose_and_repair",
                    },
                )
                c_id = c_res.json()["task_id"]
                cancelled = client.post(f"/tasks/{c_id}/cancel", headers=headers)
                self.assertEqual(cancelled.status_code, 200)
                self.assertEqual(cancelled.json()["state"], "CANCELLED")
            finally:
                db.close()


if __name__ == "__main__":
    unittest.main()
