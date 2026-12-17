"""Central task orchestration engine driving the MotoPilot state machine."""

from __future__ import annotations

import logging
import sqlite3

from laptop.core.execution_service import ExecutionService
from laptop.core.models import AutonomyLevel, ProposedAction, TaskRecord, TaskRequest
from laptop.core.operation_models import OperationError
from laptop.core.policy_engine import AuthorizationError, PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState, is_terminal_state
from laptop.security.permissions import ApprovalError, ApprovalStatus
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import WorkerError, WorkerRegistry


class OrchestratorError(RuntimeError):
    """Raised when task orchestration encounters a fatal lookup or state error."""


logger = logging.getLogger(__name__)


class Orchestrator:
    """Drives tasks through validation, planning, diagnostics, approval, execution, and verification."""

    def __init__(
        self,
        worker_registry: WorkerRegistry,
        policy_engine: PolicyEngine,
        execution_service: ExecutionService,
        task_service: TaskService,
        task_repo: TaskRepository,
        approval_repo: ApprovalRepository,
        audit_repo: AuditRepository,
    ) -> None:
        self._workers = worker_registry
        self._policy = policy_engine
        self._exec = execution_service
        self._task_service = task_service
        self._tasks = task_repo
        self._approvals = approval_repo
        self._audit = audit_repo

    def submit_and_run(
        self, request: TaskRequest, dry_run: bool | None = None
    ) -> tuple[TaskRecord, bool]:
        """Submit a task (idempotent by request_id) and run until completion or approval gate."""
        task, created = self._task_service.create_or_get(request)
        if not created:
            return task, False
        return self.run_task(task.task_id, dry_run=dry_run), True

    def run_task(self, task_id: str, dry_run: bool | None = None) -> TaskRecord:
        task = self._tasks.get(task_id)
        if task is None:
            raise OrchestratorError(f"Unknown task: {task_id}")
        if is_terminal_state(task.state):
            return task

        try:
            self._task_service.transition(task, TaskState.VALIDATING, "Resolving intent and worker")
            worker = self._workers.resolve_intent(task.request.intent)
            validated_params = worker.validate_parameters(
                task.request.intent, task.request.parameters
            )
            task.worker_name = worker.name

            self._task_service.transition(task, TaskState.PLANNING, f"Selected worker '{worker.name}'")
            # Replace parameters with validated copy for downstream steps
            task.request.parameters.clear()
            task.request.parameters.update(validated_params)

            self._task_service.transition(task, TaskState.DIAGNOSING, "Running worker diagnostics")
            findings = worker.diagnose(task)
            task.diagnostics.extend(findings)
            self._tasks.add_diagnostics(task.task_id, findings)

            if task.request.requested_autonomy == AutonomyLevel.DIAGNOSE_ONLY:
                self._task_service.transition(
                    task, TaskState.COMPLETED, "Diagnose-only task completed"
                )
                return task

            proposed = worker.propose_actions(task, findings)
            task.proposed_actions.extend(proposed)
            self._tasks.add_proposed_actions(task.task_id, proposed)

            if not proposed:
                self._task_service.transition(
                    task, TaskState.COMPLETED, "No follow-up actions required"
                )
                return task

            needs_approval: list[ProposedAction] = []
            for action in proposed:
                decision = self._policy.evaluate(action, dry_run_override=dry_run)
                if not decision.allowed:
                    task.error_message = decision.reason
                    self._task_service.transition(
                        task,
                        TaskState.REQUIRES_MANUAL_INTERVENTION,
                        f"Blocked by policy: {decision.reason}",
                    )
                    return task
                if decision.requires_approval or (
                    task.request.requested_autonomy == AutonomyLevel.DIAGNOSE_AND_PROPOSE
                ):
                    needs_approval.append(action)

            if needs_approval:
                for action in needs_approval:
                    self._approvals.issue_token(
                        task_id=task.task_id,
                        action_id=action.action_id,
                        operation_hash=action.operation_hash,
                    )
                task.approval_status = ApprovalStatus.PENDING
                self._task_service.transition(
                    task,
                    TaskState.AWAITING_APPROVAL,
                    f"Awaiting approval for {len(needs_approval)} action(s)",
                )
                return task

            return self._execute_and_verify(task, worker, proposed, token_map={}, dry_run=dry_run)

        except (WorkerError, AuthorizationError) as exc:
            logger.warning("Task %s failed during orchestration: %s", task.task_id, exc)
            task.error_message = str(exc)
            if not is_terminal_state(task.state):
                self._task_service.transition(task, TaskState.FAILED, str(exc))
            return task
        except (OperationError, OSError, sqlite3.Error, RuntimeError, ValueError) as exc:
            logger.exception("Unexpected operational error in task %s", task.task_id)
            task.error_message = f"Unexpected orchestration error: {exc}"
            if not is_terminal_state(task.state):
                self._task_service.transition(task, TaskState.FAILED, task.error_message)
            return task

    def handle_approval_decision(
        self,
        task_id: str,
        token_id: str,
        approved: bool,
        decided_by: str = "user",
        dry_run: bool | None = None,
    ) -> TaskRecord:
        """Record an approval decision and resume execution if approved."""
        task = self._tasks.get(task_id)
        if task is None:
            raise OrchestratorError(f"Unknown task: {task_id}")
        if task.state != TaskState.AWAITING_APPROVAL:
            raise OrchestratorError(
                f"Task {task_id} is not awaiting approval (state={task.state.value})"
            )

        token = self._approvals.record_decision(token_id, approved=approved, decided_by=decided_by)
        self._audit.record(
            event_type="approval.decided",
            actor=decided_by,
            task_id=task_id,
            details={"token_id": token_id, "approved": approved},
        )

        if not approved:
            task.approval_status = ApprovalStatus.REJECTED
            self._task_service.transition(task, TaskState.CANCELLED, "Approval rejected by user")
            return task

        task.approval_status = ApprovalStatus.APPROVED
        worker = self._workers.get(task.worker_name or "")
        matching_actions = [a for a in task.proposed_actions if a.action_id == token.action_id]
        if not matching_actions:
            task.error_message = f"Approved action {token.action_id} not found on task"
            self._task_service.transition(task, TaskState.FAILED, task.error_message)
            return task

        return self._execute_and_verify(
            task,
            worker,
            matching_actions,
            token_map={token.action_id: token.token_id},
            dry_run=dry_run,
        )

    def cancel_task(self, task_id: str, reason: str = "Cancelled by user") -> TaskRecord:
        task = self._tasks.get(task_id)
        if task is None:
            raise OrchestratorError(f"Unknown task: {task_id}")
        if is_terminal_state(task.state):
            return task

        for action in task.proposed_actions:
            self._exec.command_runner.process_manager.cancel(f"{task_id}:{action.action_id}")
        self._task_service.transition(task, TaskState.CANCELLED, reason)
        return task

    def _execute_and_verify(
        self,
        task: TaskRecord,
        worker: object,
        actions: list[ProposedAction],
        token_map: dict[str, str],
        dry_run: bool | None,
    ) -> TaskRecord:
        from laptop.workers.base import BaseWorker

        assert isinstance(worker, BaseWorker)
        self._task_service.transition(task, TaskState.EXECUTING, "Executing authorized actions")

        results = []
        for action in actions:
            try:
                res = self._exec.execute(
                    task_id=task.task_id,
                    action=action,
                    approval_token_id=token_map.get(action.action_id),
                    dry_run_override=dry_run,
                )
            except (AuthorizationError, ApprovalError) as exc:
                task.error_message = str(exc)
                self._task_service.transition(task, TaskState.FAILED, str(exc))
                return task

            results.append(res)
            task.action_results.append(res)
            if not res.success:
                task.error_message = res.error or "Action execution failed"
                self._task_service.transition(
                    task,
                    TaskState.REQUIRES_MANUAL_INTERVENTION,
                    f"Action '{action.operation_name}' failed: {task.error_message}",
                )
                return task

        self._task_service.transition(task, TaskState.VERIFYING, "Verifying outcome")
        verification = worker.verify(task, results)
        task.verification = verification
        if verification.verified:
            self._task_service.transition(task, TaskState.COMPLETED, verification.summary)
        else:
            task.error_message = verification.summary
            self._task_service.transition(
                task,
                TaskState.REQUIRES_MANUAL_INTERVENTION,
                f"Verification failed: {verification.summary}",
            )
        return task
