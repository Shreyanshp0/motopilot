"""Unit tests for BaseWorker interface and WorkerRegistry."""

from __future__ import annotations

import unittest
from typing import Any

from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.core.operation_models import OperationDefinition
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel
from laptop.workers.base import BaseWorker, WorkerError, WorkerRegistry


class DummyWorker(BaseWorker):
    name = "dummy"
    description = "Dummy worker for interface testing"

    def supported_intents(self) -> tuple[str, ...]:
        return ("dummy_check",)

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        return dict(parameters)

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        return [DiagnosticFinding(component="dummy", status="ok", summary="All good")]

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        return [
            ProposedAction(
                action_id="a1",
                worker_name=self.name,
                operation_name="dummy_op",
                description="No-op",
                permission_level=PermissionLevel.READ_ONLY,
                argv=("echo", "ok"),
            )
        ]

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        return ActionResult(
            action_id=action.action_id,
            operation_name=action.operation_name,
            success=True,
            dry_run=dry_run,
            stdout="" if dry_run else "ok",
        )

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        return VerificationResult(verified=True, summary="Verified")


class TestWorkerRegistry(unittest.TestCase):
    def test_register_and_resolve(self) -> None:
        registry = WorkerRegistry()
        worker = DummyWorker()
        registry.register(worker)

        self.assertIs(registry.get("dummy"), worker)
        self.assertIs(registry.resolve_intent("dummy_check"), worker)
        caps = registry.list_capabilities()
        self.assertEqual(len(caps), 1)
        self.assertEqual(caps[0].supported_intents, ("dummy_check",))

    def test_duplicate_worker_and_intent_rejected(self) -> None:
        registry = WorkerRegistry()
        registry.register(DummyWorker())
        with self.assertRaises(WorkerError):
            registry.register(DummyWorker())

        class ConflictingWorker(DummyWorker):
            name = "other"

        with self.assertRaises(WorkerError):
            registry.register(ConflictingWorker())

    def test_unknown_lookup_raises(self) -> None:
        registry = WorkerRegistry()
        with self.assertRaises(WorkerError):
            registry.get("missing")
        with self.assertRaises(WorkerError):
            registry.resolve_intent("unknown_intent")

    def test_dry_run_execution(self) -> None:
        worker = DummyWorker()
        action = ProposedAction(
            action_id="a1",
            worker_name="dummy",
            operation_name="dummy_op",
            description="No-op",
            permission_level=PermissionLevel.READ_ONLY,
            argv=("echo", "ok"),
        )
        res = worker.execute_action(action, dry_run=True)
        self.assertTrue(res.success)
        self.assertTrue(res.dry_run)

    def test_platform_and_dependency_availability_checks(self) -> None:
        class LinuxOnlyWorker(DummyWorker):
            name = "linux_bt"

            def required_binaries(self) -> tuple[str, ...]:
                return ("bluetoothctl", "rfkill")

        # Unsupported platform marks unavailable and blocks resolve_intent
        reg_win = WorkerRegistry(platform_name="win32", which_fn=lambda _: "/usr/bin/x")
        reg_win.register(LinuxOnlyWorker())
        self.assertFalse(reg_win.is_available("linux_bt"))
        self.assertEqual(reg_win.match_capabilities(available_only=True), [])
        with self.assertRaises(WorkerError):
            reg_win.resolve_intent("dummy_check")

        # Missing binary marks unavailable and raises if require_available=True
        reg_missing = WorkerRegistry(
            platform_name="linux",
            which_fn=lambda b: "/usr/bin/rfkill" if b == "rfkill" else None,
        )
        reg_missing.register(LinuxOnlyWorker())
        self.assertFalse(reg_missing.is_available("linux_bt"))
        caps = reg_missing.list_capabilities()
        self.assertIn("bluetoothctl", caps[0].unavailable_reason or "")
        with self.assertRaises(WorkerError):
            reg_missing.register(DummyWorker())  # intent conflict still rejected

        reg_strict = WorkerRegistry(platform_name="linux", which_fn=lambda _: None)
        with self.assertRaises(WorkerError):
            reg_strict.register(LinuxOnlyWorker(), require_available=True)

    def _op(self, op_id: str, worker: str) -> OperationDefinition:
        return OperationDefinition(
            operation_id=op_id,
            worker=worker,
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=5,
            requires_approval=False,
            description=f"Test op {op_id}",
            command_builder=lambda _p: ("echo", "ok"),
        )

    def test_operation_validation_matching_and_empty_workers(self) -> None:
        class DeclaredWorker(DummyWorker):
            def declared_operations(self) -> tuple[str, ...]:
                return ("dummy.b", "dummy.a")

        op_reg = OperationRegistry()
        op_reg.register(self._op("dummy.a", "dummy"))
        op_reg.register(self._op("dummy.b", "dummy"))
        op_reg.freeze()

        reg = WorkerRegistry(operation_registry=op_reg)
        reg.register(DeclaredWorker())
        self.assertIs(reg.resolve_intent("dummy_check").worker_id, "dummy")

        # Empty declared + empty registered succeeds
        class EmptyOpsWorker(DummyWorker):
            name = "empty"

            def supported_intents(self) -> tuple[str, ...]:
                return ("empty_check",)

        reg.register(EmptyOpsWorker())
        self.assertIs(reg.resolve_intent("empty_check").worker_id, "empty")

    def test_operation_validation_rejects_mismatches_atomically(self) -> None:
        class MissingOpWorker(DummyWorker):
            def declared_operations(self) -> tuple[str, ...]:
                return ("dummy.registered", "dummy.missing")

        op_reg = OperationRegistry()
        op_reg.register(self._op("dummy.registered", "dummy"))
        op_reg.register(self._op("other.op", "other"))
        op_reg.freeze()

        reg = WorkerRegistry(operation_registry=op_reg)
        with self.assertRaises(WorkerError) as ctx:
            reg.register(MissingOpWorker())
        self.assertIn("missing=['dummy.missing']", str(ctx.exception))
        # Must not partially register worker or reserve its intents
        with self.assertRaises(WorkerError):
            reg.get("dummy")
        with self.assertRaises(WorkerError):
            reg.resolve_intent("dummy_check")

        # Unexpected registered operation for worker (declared is empty)
        with self.assertRaises(WorkerError) as ctx2:
            reg.register(DummyWorker())
        self.assertIn("unexpected=['dummy.registered']", str(ctx2.exception))

        # Ownership mismatch: worker declares operation owned by 'other'
        class CrossOwnerWorker(DummyWorker):
            name = "thief"

            def supported_intents(self) -> tuple[str, ...]:
                return ("thief_check",)

            def declared_operations(self) -> tuple[str, ...]:
                return ("other.op",)

        with self.assertRaises(WorkerError) as ctx3:
            reg.register(CrossOwnerWorker())
        self.assertIn("missing=['other.op']", str(ctx3.exception))
        with self.assertRaises(WorkerError):
            reg.resolve_intent("thief_check")

        # Registry has op for worker, worker declares subset
        class SubsetWorker(DummyWorker):
            def declared_operations(self) -> tuple[str, ...]:
                return ()

        with self.assertRaises(WorkerError):
            reg.register(SubsetWorker())


if __name__ == "__main__":
    unittest.main()
