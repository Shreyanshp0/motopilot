"""Unit tests for Phase H: Bluetooth Diagnostic Worker (mocked command outputs)."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from laptop.core.config import PermissionsConfig
from laptop.core.execution_service import ExecutionService
from laptop.core.models import ActionResult, AutonomyLevel, TaskRequest, TaskSource
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import WorkerRegistry
from laptop.workers.bluetooth import BluetoothWorker, register_bluetooth_operations


class TestBluetoothWorker(unittest.TestCase):
    def _setup_orchestrator(
        self, tmpdir: str, outputs: dict[str, ActionResult]
    ) -> tuple[Orchestrator, Database]:
        db = Database(Path(tmpdir) / "bt.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db)
        audit_repo = AuditRepository(db)

        op_reg = OperationRegistry()
        register_bluetooth_operations(op_reg)
        op_reg.freeze()

        mock_runner = MagicMock()
        mock_runner.run.side_effect = lambda auth, execution_id=None: outputs[auth.operation_id]

        policy = PolicyEngine(PermissionsConfig())
        exec_svc = ExecutionService(op_reg, policy, mock_runner, approval_repo, audit_repo, task_repo)

        worker_reg = WorkerRegistry()
        worker_reg.register(BluetoothWorker(exec_svc, op_reg))

        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        return orch, db

    def test_healthy_bluetooth_diagnostics(self) -> None:
        outputs = {
            "bluetooth.service.status": ActionResult(
                "1", "bluetooth.service.status", True, exit_code=0,
                stdout="Active: active (running) since Thu",
            ),
            "bluetooth.rfkill.list": ActionResult(
                "2", "bluetooth.rfkill.list", True, exit_code=0,
                stdout="0: hci0: Bluetooth\n\tSoft blocked: no\n\tHard blocked: no\n",
            ),
            "bluetooth.controller.show": ActionResult(
                "3", "bluetooth.controller.show", True, exit_code=0,
                stdout="Controller AA:BB:CC:DD:EE:FF\n\tPowered: yes\n",
            ),
            "bluetooth.devices.list": ActionResult(
                "4", "bluetooth.devices.list", True, exit_code=0,
                stdout="Device 11:22:33:44:55:66 Headphones\n",
            ),
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._setup_orchestrator(tmpdir, outputs)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-ok",
                    source=TaskSource.MOBILE_VOICE,
                    intent="diagnose_bluetooth",
                    requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
                )
            )
            self.assertEqual(task.state, TaskState.COMPLETED)
            self.assertEqual(len(task.diagnostics), 4)
            self.assertTrue(all(d.status == "ok" for d in task.diagnostics))
            db.close()

    def test_missing_adapter_blocked_radio_stopped_service(self) -> None:
        outputs = {
            "bluetooth.service.status": ActionResult(
                "1", "bluetooth.service.status", False, exit_code=3,
                stdout="Active: inactive (dead)",
            ),
            "bluetooth.rfkill.list": ActionResult(
                "2", "bluetooth.rfkill.list", True, exit_code=0,
                stdout="0: hci0: Bluetooth\n\tSoft blocked: yes\n\tHard blocked: no\n",
            ),
            "bluetooth.controller.show": ActionResult(
                "3", "bluetooth.controller.show", False, exit_code=1,
                stdout="No default controller available",
            ),
            "bluetooth.devices.list": ActionResult(
                "4", "bluetooth.devices.list", True, exit_code=0,
                stdout="",
            ),
        }
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._setup_orchestrator(tmpdir, outputs)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-fail",
                    source=TaskSource.API,
                    intent="diagnose_bluetooth",
                )
            )
            self.assertEqual(task.state, TaskState.COMPLETED)
            classifications = {
                d.component: d.details.get("classification") for d in task.diagnostics
            }
            self.assertEqual(classifications["bluetooth.service"], "service_stopped")
            self.assertEqual(classifications["bluetooth.rfkill"], "radio_blocked")
            self.assertEqual(classifications["bluetooth.controller"], "adapter_unavailable")
            self.assertEqual(classifications["bluetooth.devices"], "device_unavailable")
            db.close()


if __name__ == "__main__":
    unittest.main()
