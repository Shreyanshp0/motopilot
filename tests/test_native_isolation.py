"""Comprehensive tests for MotoPilot 0.4.1: Native Execution Isolation & Reliability."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any

from laptop.core.config import PermissionsConfig
from laptop.core.execution_service import ExecutionService
from laptop.core.models import ProposedAction, TaskRecord, TaskRequest, TaskSource
from laptop.core.operation_models import OperationDefinition, OperationError, ParameterSpec
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import AuthorizationError, PolicyEngine
from laptop.execution.bounded_json import SerializationError, encode_bounded_json
from laptop.execution.command_runner import CommandRunner
from laptop.execution.execution_models import ExecutionAuthorization, ExecutionError
from laptop.execution.native_runner import NativeRunner
from laptop.security.permissions import PermissionLevel
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository


def _h_pid(_p: dict[str, Any]) -> dict[str, Any]:
    return {"pid": os.getpid()}


def _h_sleep(p: dict[str, Any]) -> dict[str, Any]:
    pid_file = p.get("pid_file", "")
    if pid_file:
        Path(pid_file).write_text(str(os.getpid()), encoding="utf-8")
    time.sleep(10)
    return {"done": True}


def _h_crash(_p: dict[str, Any]) -> dict[str, Any]:
    os._exit(42)


def _h_non_json(_p: dict[str, Any]) -> dict[str, Any]:
    return {"bad": object()}


def _h_oversized(_p: dict[str, Any]) -> dict[str, Any]:
    return {"text": "🚀" * 100}


def build_test_native_registry() -> OperationRegistry:
    """Trusted test bootstrapper used inside spawned child processes."""
    reg = OperationRegistry()
    reg.register(
        OperationDefinition(
            operation_id="test.native.pid",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=5,
            requires_approval=False,
            description="Return child PID",
            native_handler=_h_pid,
        )
    )
    reg.register(
        OperationDefinition(
            operation_id="test.native.sleep",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=1,
            requires_approval=False,
            description="Sleep in child",
            parameter_specs=(
                ParameterSpec(name="pid_file", param_type=str, required=False, default=""),
            ),
            native_handler=_h_sleep,
        )
    )
    reg.register(
        OperationDefinition(
            operation_id="test.native.sleep_long",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=10,
            requires_approval=False,
            description="Sleep longer for cancellation test",
            parameter_specs=(
                ParameterSpec(name="pid_file", param_type=str, required=False, default=""),
            ),
            native_handler=_h_sleep,
        )
    )
    reg.register(
        OperationDefinition(
            operation_id="test.native.crash",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=5,
            requires_approval=False,
            description="Crash child",
            native_handler=_h_crash,
        )
    )
    reg.register(
        OperationDefinition(
            operation_id="test.native.non_json",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=5,
            requires_approval=False,
            description="Non-serializable return",
            native_handler=_h_non_json,
        )
    )
    reg.register(
        OperationDefinition(
            operation_id="test.native.oversized",
            worker="system",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=5,
            requires_approval=False,
            description="Oversized multibyte UTF-8 return",
            native_handler=_h_oversized,
            max_output_bytes=120,
        )
    )
    reg.freeze()
    return reg


BOOTSTRAP = "tests.test_native_isolation:build_test_native_registry"


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


class TestNativeIsolation(unittest.TestCase):
    def _env(
        self, tmpdir: str, max_concurrent: int = 4
    ) -> tuple[ExecutionService, TaskRepository, AuditRepository, OperationRegistry, Database]:
        db = Database(Path(tmpdir) / "iso.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db)
        audit_repo = AuditRepository(db)
        op_reg = build_test_native_registry()
        policy = PolicyEngine(PermissionsConfig())
        runner = CommandRunner(op_reg)
        native_runner = NativeRunner(
            op_reg, max_concurrent=max_concurrent, registry_bootstrap=BOOTSTRAP
        )
        exec_svc = ExecutionService(
            op_reg,
            policy,
            runner,
            approval_repo,
            audit_repo,
            task_repo,
            native_runner=native_runner,
        )
        return exec_svc, task_repo, audit_repo, op_reg, db

    def _create_task(self, task_repo: TaskRepository, req_id: str) -> TaskRecord:
        task = TaskRecord(
            request=TaskRequest(request_id=req_id, source=TaskSource.API, intent="test")
        )
        task_repo.create(task)
        return task

    def _action(
        self,
        op_id: str,
        action_id: str = "a1",
        params: dict[str, Any] | None = None,
    ) -> ProposedAction:
        return ProposedAction(
            action_id=action_id,
            worker_name="system",
            operation_name=op_id,
            description="test",
            permission_level=PermissionLevel.READ_ONLY,
            argv=(),
            parameters=params or {},
        )

    def test_runs_in_separate_process_and_audits_completed(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            exec_svc, task_repo, audit_repo, _, db = self._env(tmpdir)
            task = self._create_task(task_repo, "iso-pid")
            res = exec_svc.execute(task.task_id, self._action("test.native.pid"))
            self.assertTrue(res.success)
            data = json.loads(res.stdout)
            self.assertFalse(data["truncated"])
            self.assertNotEqual(data["data"]["pid"], os.getpid())

            events = [e.event_type for e in audit_repo.list_for_task(task.task_id)]
            self.assertEqual(events, ["execution.authorized", "execution.completed"])
            db.close()

    def test_timeout_kills_process_and_audits_timed_out(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pid_file = Path(tmpdir) / "sleep.pid"
            exec_svc, task_repo, audit_repo, _, db = self._env(tmpdir)
            task = self._create_task(task_repo, "iso-timeout")
            res = exec_svc.execute(
                task.task_id,
                self._action("test.native.sleep", params={"pid_file": str(pid_file)}),
            )
            self.assertFalse(res.success)
            self.assertIn("timed out", res.error.lower())
            if pid_file.exists():
                child_pid = int(pid_file.read_text(encoding="utf-8"))
                self.assertFalse(_pid_alive(child_pid))

            events = [e.event_type for e in audit_repo.list_for_task(task.task_id)]
            self.assertEqual(events, ["execution.authorized", "execution.timed_out"])
            loaded = task_repo.get(task.task_id)
            assert loaded is not None
            self.assertEqual(len(loaded.action_results), 1)
            db.close()

    def test_cancellation_isolates_tasks_and_kills_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pid_file = Path(tmpdir) / "cancel.pid"
            exec_svc, task_repo, audit_repo, _, db = self._env(tmpdir)
            task_a = self._create_task(task_repo, "iso-cancel-a")
            task_b = self._create_task(task_repo, "iso-cancel-b")

            def _cancel_a() -> None:
                for _ in range(50):
                    if pid_file.exists():
                        break
                    time.sleep(0.05)
                exec_svc.cancel_task(task_a.task_id)

            t = threading.Thread(target=_cancel_a, daemon=True)
            t.start()
            res_a = exec_svc.execute(
                task_a.task_id,
                self._action("test.native.sleep_long", params={"pid_file": str(pid_file)}),
            )
            t.join(timeout=3.0)

            self.assertFalse(res_a.success)
            self.assertIn("cancelled", res_a.error.lower())
            child_pid = int(pid_file.read_text(encoding="utf-8"))
            self.assertFalse(_pid_alive(child_pid))

            events_a = [e.event_type for e in audit_repo.list_for_task(task_a.task_id)]
            self.assertEqual(events_a, ["execution.authorized", "execution.cancelled"])

            # Cancelling task_a must not affect task_b
            res_b = exec_svc.execute(task_b.task_id, self._action("test.native.pid"))
            self.assertTrue(res_b.success)
            # Cancelling after completion returns False
            self.assertFalse(exec_svc.native_runner.cancel(f"{task_b.task_id}:a1"))
            db.close()

    def test_crash_and_non_serializable_and_oversized_utf8(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            exec_svc, task_repo, audit_repo, _, db = self._env(tmpdir)

            t_crash = self._create_task(task_repo, "iso-crash")
            r_crash = exec_svc.execute(t_crash.task_id, self._action("test.native.crash"))
            self.assertFalse(r_crash.success)
            self.assertIn("crashed", r_crash.error.lower())
            self.assertEqual(
                [e.event_type for e in audit_repo.list_for_task(t_crash.task_id)],
                ["execution.authorized", "execution.failed"],
            )

            t_non = self._create_task(task_repo, "iso-nonjson")
            r_non = exec_svc.execute(t_non.task_id, self._action("test.native.non_json"))
            self.assertFalse(r_non.success)
            self.assertIn("serialization_error", r_non.error)

            t_over = self._create_task(task_repo, "iso-over")
            r_over = exec_svc.execute(t_over.task_id, self._action("test.native.oversized"))
            self.assertTrue(r_over.success)
            self.assertLessEqual(len(r_over.stdout.encode("utf-8")), 120)
            parsed = json.loads(r_over.stdout)
            self.assertTrue(parsed["truncated"])

            # Direct bounded_json checks
            with self.assertRaises(SerializationError):
                encode_bounded_json({"x": object()}, 100)
            db.close()

    def test_concurrency_limit_and_slot_release(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            pid_file = Path(tmpdir) / "conc.pid"
            exec_svc, task_repo, _, _, db = self._env(tmpdir, max_concurrent=1)
            t1 = self._create_task(task_repo, "conc-1")
            t2 = self._create_task(task_repo, "conc-2")
            t3 = self._create_task(task_repo, "conc-3")

            results: list[Any] = []

            def _run_slow() -> None:
                results.append(
                    exec_svc.execute(
                        t1.task_id,
                        self._action("test.native.sleep", params={"pid_file": str(pid_file)}),
                    )
                )

            th = threading.Thread(target=_run_slow, daemon=True)
            th.start()
            for _ in range(50):
                if pid_file.exists():
                    break
                time.sleep(0.05)

            # While t1 holds the single slot, t2 is immediately rejected
            r2 = exec_svc.execute(t2.task_id, self._action("test.native.pid"))
            self.assertFalse(r2.success)
            self.assertIn("concurrency limit", r2.error.lower())
            th.join(timeout=5.0)

            # After t1 times out, the slot is released for t3
            r3 = exec_svc.execute(t3.task_id, self._action("test.native.pid"))
            self.assertTrue(r3.success)
            db.close()

    def test_security_boundaries_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            exec_svc, task_repo, audit_repo, _op_reg, db = self._env(tmpdir)
            task = self._create_task(task_repo, "sec-1")

            # Native handler cannot be Level 2 or require approval
            with self.assertRaises(OperationError):
                OperationDefinition(
                    operation_id="bad.native",
                    worker="system",
                    permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                    timeout_seconds=5,
                    requires_approval=True,
                    description="bad",
                    native_handler=_h_pid,
                )

            # Unregistered operation fails before any audit event
            with self.assertRaises(AuthorizationError):
                exec_svc.execute(task.task_id, self._action("arbitrary.python.eval"))
            self.assertEqual(audit_repo.list_for_task(task.task_id), [])

            # Tampered ExecutionAuthorization rejected by NativeRunner
            with self.assertRaises(ExecutionError):
                exec_svc.native_runner.run(
                    ExecutionAuthorization(
                        task_id="t",
                        action_id="a",
                        operation_id="test.native.pid",
                        operation_hash="h",
                        argv=(),
                        timeout_seconds=5,
                        max_output_bytes=100,
                        is_native=False,
                    )
                )

            # Dry-run never spawns native handler (even crash handler succeeds in dry-run)
            dry_res = exec_svc.execute(
                task.task_id,
                self._action("test.native.crash"),
                dry_run_override=True,
            )
            self.assertTrue(dry_res.success)
            self.assertTrue(dry_res.dry_run)
            db.close()


if __name__ == "__main__":
    unittest.main()
