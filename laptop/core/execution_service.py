"""Controlled execution service enforcing registry, policy, approval, and audit."""

from __future__ import annotations

from laptop.core.models import ActionResult, ProposedAction
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import PolicyEngine
from laptop.execution.command_runner import CommandRunner
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.task_repository import TaskRepository


class ExecutionService:
    """Single authorized gateway from ProposedAction to CommandRunner."""

    def __init__(
        self,
        operation_registry: OperationRegistry,
        policy_engine: PolicyEngine,
        command_runner: CommandRunner,
        approval_repo: ApprovalRepository,
        audit_repo: AuditRepository,
        task_repo: TaskRepository,
    ) -> None:
        self._op_registry = operation_registry
        self._policy = policy_engine
        self._runner = command_runner
        self._approvals = approval_repo
        self._audit = audit_repo
        self._tasks = task_repo

    @property
    def command_runner(self) -> CommandRunner:
        return self._runner

    def execute(
        self,
        task_id: str,
        action: ProposedAction,
        approval_token_id: str | None = None,
        dry_run_override: bool | None = None,
    ) -> ActionResult:
        """Authorize, run, audit, and persist a single ProposedAction."""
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
            },
        )
        result = self._runner.run(auth, execution_id=f"{task_id}:{action.action_id}")
        self._tasks.add_action_result(task_id, result)
        self._audit.record(
            event_type="execution.completed" if result.success else "execution.failed",
            actor="command_runner",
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
