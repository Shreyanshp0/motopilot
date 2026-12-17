"""Controlled execution service enforcing registry, policy, approval, and audit."""

from __future__ import annotations

import logging

from laptop.core.models import ActionResult, ProposedAction
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import PolicyEngine
from laptop.execution.command_runner import CommandRunner
from laptop.execution.execution_models import ExecutionError
from laptop.execution.native_runner import NativeRunner
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.task_repository import TaskRepository

logger = logging.getLogger(__name__)


class ExecutionService:
    """Single authorized gateway from ProposedAction to CommandRunner or NativeRunner."""

    def __init__(
        self,
        operation_registry: OperationRegistry,
        policy_engine: PolicyEngine,
        command_runner: CommandRunner,
        approval_repo: ApprovalRepository,
        audit_repo: AuditRepository,
        task_repo: TaskRepository,
        native_runner: NativeRunner | None = None,
    ) -> None:
        self._op_registry = operation_registry
        self._policy = policy_engine
        self._runner = command_runner
        self._native_runner = native_runner or NativeRunner(operation_registry)
        self._approvals = approval_repo
        self._audit = audit_repo
        self._tasks = task_repo

    @property
    def command_runner(self) -> CommandRunner:
        return self._runner

    @property
    def native_runner(self) -> NativeRunner:
        return self._native_runner

    def cancel_task(self, task_id: str, action_ids: list[str] | None = None) -> None:
        """Cancel active subprocess and isolated native processes for task_id."""
        for aid in action_ids or []:
            self._runner.process_manager.cancel(f"{task_id}:{aid}")
        self._native_runner.cancel_task(task_id)

    @staticmethod
    def _classify_command_event(result: ActionResult) -> str:
        if result.success:
            return "execution.completed"
        err = result.error.lower()
        if "timed out" in err:
            return "execution.timed_out"
        if "cancelled" in err:
            return "execution.cancelled"
        return "execution.failed"

    def execute(
        self,
        task_id: str,
        action: ProposedAction,
        approval_token_id: str | None = None,
        dry_run_override: bool | None = None,
    ) -> ActionResult:
        """Authorize, run, audit, and persist a single ProposedAction."""
        # Authorization failures propagate before any execution or terminal audit event.
        auth = self._policy.authorize_execution(
            action=action,
            task_id=task_id,
            operation_registry=self._op_registry,
            approval_validator=self._approvals,
            approval_token_id=approval_token_id,
            dry_run_override=dry_run_override,
        )
        self._audit.record(
            event_type="execution.authorized",
            actor="policy_engine",
            task_id=task_id,
            details={
                "action_id": action.action_id,
                "operation_id": auth.operation_id,
                "dry_run": auth.dry_run,
                "native": auth.is_native,
            },
        )

        exec_id = f"{task_id}:{action.action_id}"
        actor = "native_runner" if auth.is_native else "command_runner"
        try:
            if auth.is_native:
                result, terminal_event = self._native_runner.run(auth, execution_id=exec_id)
            else:
                result = self._runner.run(auth, execution_id=exec_id)
                terminal_event = self._classify_command_event(result)
        except (ExecutionError, OSError, RuntimeError, ValueError) as exc:
            logger.exception("Execution error for %s", exec_id)
            result = ActionResult(
                action_id=action.action_id,
                operation_name=auth.operation_id,
                success=False,
                error=str(exc),
            )
            terminal_event = "execution.failed"

        self._tasks.add_action_result(task_id, result)
        self._audit.record(
            event_type=terminal_event,
            actor=actor,
            task_id=task_id,
            details={
                "action_id": action.action_id,
                "operation_id": auth.operation_id,
                "exit_code": result.exit_code,
                "dry_run": result.dry_run,
                "duration_ms": result.duration_ms,
            },
        )
        return result
