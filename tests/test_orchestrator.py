"""Unit tests for Phase G: Task Orchestrator and ExecutionService."""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from laptop.core.config import PermissionsConfig
from laptop.core.execution_service import ExecutionService
from laptop.core.models import (
    ActionResult,
    AutonomyLevel,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    TaskRequest,
    TaskSource,
    VerificationResult,
)
from laptop.core.operation_models import OperationDefinition
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.execution.command_runner import CommandRunner
from laptop.security.permissions import PermissionLevel
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import BaseWorker, WorkerRegistry


class MockSystemWorker(BaseWorker):
    name = "system"
    description = "Mock system worker"

    def supported_intents(self) -> tuple[str, ...]:
        return ("read_check", "mod_action")

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        return dict(parameters)

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        return [DiagnosticFinding(component="sys", status="ok", summary="Checked")]

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        if task.request.intent == "read_check":
            return [
                ProposedAction(
                    action_id=f"{task.task_id}-a1",
                    worker_name="system",
                    operation_name="sys.echo",
                    description="Read-only echo",
                    permission_level=PermissionLevel.READ_ONLY,
                    argv=(sys.executable, "-c", "print('hello')"),
                )
            ]
        return [
            ProposedAction(
                action_id=f"{task.task_id}-a2",
                worker_name="system",
                operation_name="sys.mod",
                description="Level 2 modification",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                argv=(sys.executable, "-c", "print('modified')"),
            )
        ]

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        raise AssertionError("Workers must not execute directly")

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        return VerificationResult(verified=all(r.success for r in results), summary="OK")


class TestOrchestrator(unittest.TestCase):
    def _build_env(self, tmpdir: str) -> tuple[Orchestrator, ApprovalRepository, Database]:
        db = Database(Path(tmpdir) / "test.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db, default_ttl_seconds=120)
        audit_repo = AuditRepository(db)

        op_reg = OperationRegistry()
        op_reg.register(
            OperationDefinition(
                operation_id="sys.echo",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Echo",
                command_builder=lambda p: (sys.executable, "-c", "print('hello')"),
            )
        )
        op_reg.register(
            OperationDefinition(
                operation_id="sys.mod",
                worker="system",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                timeout_seconds=5,
                requires_approval=True,
                description="Modify",
                command_builder=lambda p: (sys.executable, "-c", "print('modified')"),
            )
        )
        op_reg.freeze()

        worker_reg = WorkerRegistry()
        worker_reg.register(MockSystemWorker())

        policy = PolicyEngine(PermissionsConfig())
        runner = CommandRunner(op_reg)
        exec_svc = ExecutionService(op_reg, policy, runner, approval_repo, audit_repo, task_repo)
        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        return orch, approval_repo, db

    def test_read_only_auto_executes_and_deduplicates(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, _, db = self._build_env(tmpdir)
            req = TaskRequest(
                request_id="req-1",
                source=TaskSource.API,
                intent="read_check",
                requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
            )
            task, created = orch.submit_and_run(req)
            self.assertTrue(created)
            self.assertEqual(task.state, TaskState.COMPLETED)
            self.assertEqual(len(task.action_results), 1)
            self.assertEqual(task.action_results[0].stdout.strip(), "hello")

            # Duplicate request_id returns existing task without re-running
            dup, created2 = orch.submit_and_run(req)
            self.assertFalse(created2)
            self.assertEqual(dup.task_id, task.task_id)
            db.close()

    def test_approval_gate_and_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, approvals, db = self._build_env(tmpdir)
            req = TaskRequest(
                request_id="req-2",
                source=TaskSource.MOBILE_VOICE,
                intent="mod_action",
                requested_autonomy=AutonomyLevel.DIAGNOSE_AND_REPAIR,
            )
            task, _ = orch.submit_and_run(req)
            self.assertEqual(task.state, TaskState.AWAITING_APPROVAL)

            tokens = approvals.list_for_task(task.task_id)
            self.assertEqual(len(tokens), 1)

            resumed = orch.handle_approval_decision(
                task.task_id, tokens[0].token_id, approved=True
            )
            self.assertEqual(resumed.state, TaskState.COMPLETED)
            self.assertEqual(resumed.action_results[0].stdout.strip(), "modified")
            db.close()

    def test_unknown_intent_fails_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, _, db = self._build_env(tmpdir)
            req = TaskRequest(
                request_id="req-3",
                source=TaskSource.API,
                intent="nonexistent_intent",
            )
            task, _ = orch.submit_and_run(req)
            self.assertEqual(task.state, TaskState.FAILED)
            db.close()


if __name__ == "__main__":
    unittest.main()
