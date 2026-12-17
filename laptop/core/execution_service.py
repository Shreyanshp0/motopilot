"""Controlled execution service enforcing registry, policy, approval, and audit."""

from __future__ import annotations

import json
import time
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError

from laptop.core.models import ActionResult, ProposedAction
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import PolicyEngine
from laptop.execution.command_runner import CommandRunner
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.task_repository import TaskRepository


class ExecutionService:
    """Single authorized gateway from ProposedAction to CommandRunner or native handlers."""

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

    def _run_native(self, auth: ExecutionAuthorization) -> ActionResult:
        if auth.dry_run:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=True,
                dry_run=True,
                exit_code=0,
                stdout=f"[DRY-RUN] Would run native diagnostic: {auth.operation_id}",
                duration_ms=0,
            )

        _, _, handler = self._op_registry.resolve_native_handler(
            auth.operation_id, auth.parameters
        )
        start = time.monotonic()
        pool = ThreadPoolExecutor(max_workers=1)
        future = pool.submit(handler, auth.parameters)
        try:
            payload = future.result(timeout=auth.timeout_seconds)
            encoded = json.dumps(payload, separators=(",", ":"))
            raw_bytes = encoded.encode("utf-8")
            if len(raw_bytes) > auth.max_output_bytes:
                truncated = raw_bytes[: auth.max_output_bytes].decode("utf-8", errors="ignore")
                stdout = truncated + "\n...[truncated]"
            else:
                stdout = encoded
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=True,
                exit_code=0,
                stdout=stdout,
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except FuturesTimeoutError:
            future.cancel()
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                error=f"Native diagnostic timed out after {auth.timeout_seconds}s",
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except (OSError, ValueError, RuntimeError) as exc:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                error=str(exc),
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        finally:
            pool.shutdown(wait=False, cancel_futures=True)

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
                "native": auth.is_native,
            },
        )
        if auth.is_native:
            result = self._run_native(auth)
            actor = "native_diagnostic"
        else:
            result = self._runner.run(auth, execution_id=f"{task_id}:{action.action_id}")
            actor = "command_runner"

        self._tasks.add_action_result(task_id, result)
        self._audit.record(
            event_type="execution.completed" if result.success else "execution.failed",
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
