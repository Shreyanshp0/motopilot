"""Tests for ConnectivityWorker, controlled Bluetooth repair, verification, and Polkit boundary."""

from __future__ import annotations

import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import MagicMock

from laptop.core.config import PermissionsConfig
from laptop.core.execution_service import ExecutionService
from laptop.core.models import ActionResult, AutonomyLevel, TaskRequest, TaskSource
from laptop.core.operation_models import OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.security.privilege import PrivilegePolicy
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import WorkerRegistry
from laptop.workers.connectivity import ConnectivityWorker, register_bluetooth_operations


class TestConnectivityWorker(unittest.TestCase):
    def _setup(
        self,
        tmpdir: str,
        handler: Callable[[ExecutionAuthorization], ActionResult],
        polkit_enabled: bool = False,
    ) -> tuple[Orchestrator, ApprovalRepository, AuditRepository, WorkerRegistry, Database]:
        db = Database(Path(tmpdir) / "conn.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db, default_ttl_seconds=120)
        audit_repo = AuditRepository(db)

        op_reg = OperationRegistry()
        register_bluetooth_operations(op_reg)
        op_reg.freeze()

        mock_runner = MagicMock()
        mock_runner.run.side_effect = lambda auth, execution_id=None: handler(auth)

        policy = PolicyEngine(
            PermissionsConfig(),
            privilege_policy=PrivilegePolicy(polkit_enabled=polkit_enabled),
        )
        exec_svc = ExecutionService(op_reg, policy, mock_runner, approval_repo, audit_repo, task_repo)

        worker_reg = WorkerRegistry(platform_name="linux", which_fn=lambda b: f"/usr/bin/{b}")
        worker_reg.register(ConnectivityWorker(exec_svc, op_reg))

        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        return orch, approval_repo, audit_repo, worker_reg, db

    def test_capability_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            _, _, _, worker_reg, db = self._setup(
                tmpdir,
                lambda a: ActionResult("1", a.operation_id, True, exit_code=0),
            )
            caps = worker_reg.list_capabilities()
            self.assertEqual(len(caps), 1)
            self.assertEqual(caps[0].worker_id, "connectivity")
            self.assertIn("repair_bluetooth", caps[0].supported_intents)
            self.assertIn("bluetooth.radio.unblock", caps[0].operation_ids)
            self.assertEqual(caps[0].required_binaries, ("systemctl", "rfkill", "bluetoothctl"))
            db.close()

    def test_scan_parameter_validation(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, _, _, _, db = self._setup(
                tmpdir,
                lambda a: ActionResult("1", a.operation_id, True, exit_code=0),
            )
            # Invalid timeout_sec rejected -> FAILED
            bad_task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="scan-bad",
                    source=TaskSource.API,
                    intent="scan_bluetooth_devices",
                    parameters={"timeout_sec": 999},
                )
            )
            self.assertEqual(bad_task.state, TaskState.FAILED)
            db.close()

    def test_unblock_repair_approval_and_verification_success(self) -> None:
        unblocked = False

        def _handler(auth: ExecutionAuthorization) -> ActionResult:
            nonlocal unblocked
            if auth.operation_id == "bluetooth.rfkill.list":
                state = "Soft blocked: no" if unblocked else "Soft blocked: yes"
                return ActionResult(
                    auth.action_id, auth.operation_id, True, exit_code=0,
                    stdout=f"0: hci0: Bluetooth\n\t{state}\n\tHard blocked: no\n",
                )
            if auth.operation_id == "bluetooth.radio.unblock":
                unblocked = True
                return ActionResult(auth.action_id, auth.operation_id, True, exit_code=0)
            return ActionResult(auth.action_id, auth.operation_id, True, exit_code=0)

        with tempfile.TemporaryDirectory() as tmpdir:
            orch, approvals, audit, _, db = self._setup(tmpdir, _handler)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-unblock-ok",
                    source=TaskSource.MOBILE_VOICE,
                    intent="unblock_bluetooth_radio",
                    requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
                )
            )
            self.assertEqual(task.state, TaskState.AWAITING_APPROVAL)

            tokens = approvals.list_for_task(task.task_id)
            self.assertEqual(len(tokens), 1)

            resumed = orch.handle_approval_decision(
                task.task_id, tokens[0].token_id, approved=True, decided_by="user"
            )
            self.assertEqual(resumed.state, TaskState.COMPLETED)
            self.assertIsNotNone(resumed.verification)
            assert resumed.verification is not None
            self.assertTrue(resumed.verification.verified)
            events = audit.list_for_task(task.task_id)
            self.assertTrue(any(e.event_type == "execution.completed" for e in events))
            db.close()

    def test_repair_verification_failure_requires_manual_intervention(self) -> None:
        # Command exits 0, but rfkill stays hard-blocked -> must NOT report COMPLETED
        def _handler(auth: ExecutionAuthorization) -> ActionResult:
            if auth.operation_id == "bluetooth.rfkill.list":
                return ActionResult(
                    auth.action_id, auth.operation_id, True, exit_code=0,
                    stdout="0: hci0: Bluetooth\n\tSoft blocked: no\n\tHard blocked: yes\n",
                )
            return ActionResult(auth.action_id, auth.operation_id, True, exit_code=0)

        with tempfile.TemporaryDirectory() as tmpdir:
            orch, approvals, _, _, db = self._setup(tmpdir, _handler)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-unblock-fail-verif",
                    source=TaskSource.API,
                    intent="unblock_bluetooth_radio",
                    requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
                )
            )
            tokens = approvals.list_for_task(task.task_id)
            resumed = orch.handle_approval_decision(
                task.task_id, tokens[0].token_id, approved=True
            )
            self.assertEqual(resumed.state, TaskState.REQUIRES_MANUAL_INTERVENTION)
            db.close()

    def test_repair_approval_rejection_cancels_task(self) -> None:
        def _handler(auth: ExecutionAuthorization) -> ActionResult:
            return ActionResult(
                auth.action_id, auth.operation_id, True, exit_code=0,
                stdout="0: hci0: Bluetooth\n\tSoft blocked: yes\n\tHard blocked: no\n",
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            orch, approvals, _, _, db = self._setup(tmpdir, _handler)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-reject",
                    source=TaskSource.API,
                    intent="unblock_bluetooth_radio",
                    requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
                )
            )
            tokens = approvals.list_for_task(task.task_id)
            cancelled = orch.handle_approval_decision(
                task.task_id, tokens[0].token_id, approved=False
            )
            self.assertEqual(cancelled.state, TaskState.CANCELLED)
            self.assertTrue(
                all(r.operation_name != "bluetooth.radio.unblock" for r in cancelled.action_results)
            )
            db.close()

    def test_polkit_privilege_boundary_blocks_service_restart_by_default(self) -> None:
        def _handler(auth: ExecutionAuthorization) -> ActionResult:
            return ActionResult(
                auth.action_id, auth.operation_id, True, exit_code=0,
                stdout="Active: inactive (dead)",
            )

        with tempfile.TemporaryDirectory() as tmpdir:
            # Default polkit_enabled=False blocks bluetooth.service.restart
            orch, _, _, _, db = self._setup(tmpdir, _handler, polkit_enabled=False)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="bt-priv-blocked",
                    source=TaskSource.API,
                    intent="restart_bluetooth_service",
                    requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
                )
            )
            self.assertEqual(task.state, TaskState.REQUIRES_MANUAL_INTERVENTION)
            self.assertIn("Polkit", task.error_message or "")
            db.close()

        # Verify scan_bluetooth_devices parameter rejection for shell injection
        reg = OperationRegistry()
        register_bluetooth_operations(reg)
        with self.assertRaises(OperationError):
            reg.build_command("bluetooth.devices.scan", {"timeout_sec": "5; id"})


if __name__ == "__main__":
    unittest.main()
