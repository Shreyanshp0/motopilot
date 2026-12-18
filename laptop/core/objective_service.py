"""Domain service for persistent Objective lifecycle, task linking, and progress."""

from __future__ import annotations

import builtins
from typing import Any
from uuid import UUID

from laptop.core.models import TaskRecord
from laptop.core.objective_models import (
    TERMINAL_OBJECTIVE_STATUSES,
    ObjectiveConflictError,
    ObjectiveNotFoundError,
    ObjectivePriority,
    ObjectiveRecord,
    ObjectiveStatus,
    ObjectiveTaskLink,
    validate_objective_transition,
)
from laptop.core.task_states import TaskState
from laptop.security.permissions import utc_now
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.task_repository import TaskRepository

_TASK_PROGRESS_WEIGHTS: dict[TaskState, int] = {
    TaskState.CREATED: 0,
    TaskState.VALIDATING: 10,
    TaskState.PLANNING: 20,
    TaskState.DIAGNOSING: 30,
    TaskState.AWAITING_APPROVAL: 45,
    TaskState.EXECUTING: 60,
    TaskState.VERIFYING: 85,
    TaskState.COMPLETED: 100,
    TaskState.FAILED: 0,
    TaskState.CANCELLED: 0,
    TaskState.REQUIRES_MANUAL_INTERVENTION: 0,
}


def calculate_objective_progress(tasks: list[TaskRecord]) -> int:
    """Deterministically compute 0-100 progress from associated task states."""
    if not tasks:
        return 0
    total = sum(_TASK_PROGRESS_WEIGHTS.get(t.state, 0) for t in tasks)
    return round(total / len(tasks))


class ObjectiveService:
    """Manages Objective lifecycle, metadata, task associations, and progress."""

    def __init__(
        self,
        objective_repo: ObjectiveRepository,
        task_repo: TaskRepository,
        audit_repo: AuditRepository,
    ) -> None:
        self._objectives = objective_repo
        self._tasks = task_repo
        self._audit = audit_repo

    def _require(self, objective_id: UUID | str) -> ObjectiveRecord:
        record = self._objectives.get_by_id(objective_id)
        if record is None:
            raise ObjectiveNotFoundError(f"Objective not found: {objective_id}")
        return record

    def create(
        self,
        title: str,
        description: str | None = None,
        priority: ObjectivePriority = ObjectivePriority.NORMAL,
        metadata: dict[str, Any] | None = None,
    ) -> ObjectiveRecord:
        record = ObjectiveRecord(
            title=title,
            description=description,
            priority=priority,
            metadata=metadata or {},
        )
        self._objectives.create(record)
        self._audit.record(
            event_type="objective.created",
            actor="objective_service",
            details={"objective_id": str(record.id), "priority": priority.value},
        )
        return record

    def get(self, objective_id: UUID | str) -> ObjectiveRecord | None:
        return self._objectives.get_by_id(objective_id)

    def list(
        self,
        status: ObjectiveStatus | None = None,
        priority: ObjectivePriority | None = None,
        limit: int = 100,
    ) -> list[ObjectiveRecord]:
        return self._objectives.list(status=status, priority=priority, limit=limit)

    def update_metadata(
        self,
        objective_id: UUID | str,
        title: str | None = None,
        description: str | None = None,
        priority: ObjectivePriority | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> ObjectiveRecord:
        record = self._require(objective_id)
        if record.status in TERMINAL_OBJECTIVE_STATUSES:
            raise ObjectiveConflictError(
                f"Cannot update metadata for terminal objective (status={record.status.value})"
            )
        updates: dict[str, Any] = {"updated_at": utc_now()}
        if title is not None:
            updates["title"] = title
        if description is not None:
            updates["description"] = description
        if priority is not None:
            updates["priority"] = priority
        if metadata is not None:
            updates["metadata"] = metadata
        updated = record.model_copy(update=updates)
        return self._objectives.update(updated)

    def _transition(
        self,
        objective_id: UUID | str,
        target: ObjectiveStatus,
        *,
        failure_reason: str | None = None,
    ) -> ObjectiveRecord:
        record = self._require(objective_id)
        validate_objective_transition(record.status, target)
        now = utc_now()
        updates: dict[str, Any] = {"status": target, "updated_at": now}
        if target == ObjectiveStatus.ACTIVE and record.started_at is None:
            updates["started_at"] = now
        elif target == ObjectiveStatus.COMPLETED:
            updates["completed_at"] = now
        elif target == ObjectiveStatus.CANCELLED:
            updates["cancelled_at"] = now
        elif target == ObjectiveStatus.FAILED:
            updates["failure_reason"] = failure_reason or "Objective failed"

        updated = self._objectives.update(record.model_copy(update=updates))
        self._audit.record(
            event_type="objective.status_changed",
            actor="objective_service",
            details={
                "objective_id": str(updated.id),
                "from_status": record.status.value,
                "to_status": target.value,
            },
        )
        return updated

    def start(self, objective_id: UUID | str) -> ObjectiveRecord:
        record = self._require(objective_id)
        if record.status != ObjectiveStatus.PENDING:
            raise ObjectiveConflictError(
                f"Can only start pending objective (current={record.status.value})"
            )
        return self._transition(objective_id, ObjectiveStatus.ACTIVE)

    def pause(self, objective_id: UUID | str) -> ObjectiveRecord:
        return self._transition(objective_id, ObjectiveStatus.PAUSED)

    def resume(self, objective_id: UUID | str) -> ObjectiveRecord:
        record = self._require(objective_id)
        if record.status != ObjectiveStatus.PAUSED:
            raise ObjectiveConflictError(
                f"Can only resume paused objective (current={record.status.value})"
            )
        return self._transition(objective_id, ObjectiveStatus.ACTIVE)

    def cancel(self, objective_id: UUID | str) -> ObjectiveRecord:
        return self._transition(objective_id, ObjectiveStatus.CANCELLED)

    def complete(self, objective_id: UUID | str) -> ObjectiveRecord:
        return self._transition(objective_id, ObjectiveStatus.COMPLETED)

    def fail(self, objective_id: UUID | str, reason: str = "Objective failed") -> ObjectiveRecord:
        return self._transition(objective_id, ObjectiveStatus.FAILED, failure_reason=reason)

    def attach_task(
        self,
        objective_id: UUID | str,
        task_id: str,
        task_order: int | None = None,
    ) -> ObjectiveTaskLink:
        record = self._require(objective_id)
        if record.status in TERMINAL_OBJECTIVE_STATUSES:
            raise ObjectiveConflictError(
                f"Cannot attach task to terminal objective (status={record.status.value})"
            )
        if self._tasks.get(task_id) is None:
            raise ObjectiveNotFoundError(f"Task not found: {task_id}")
        link = self._objectives.attach_task(objective_id, task_id, task_order=task_order)
        self.recalculate_progress(objective_id)
        self._audit.record(
            event_type="objective.task_attached",
            actor="objective_service",
            task_id=task_id,
            details={"objective_id": str(objective_id), "task_order": link.task_order},
        )
        return link

    def detach_task(self, objective_id: UUID | str, task_id: str) -> bool:
        record = self._require(objective_id)
        if record.status not in (ObjectiveStatus.PENDING, ObjectiveStatus.PAUSED):
            raise ObjectiveConflictError(
                f"Cannot detach task when objective is {record.status.value}"
            )
        removed = self._objectives.detach_task(objective_id, task_id)
        if removed:
            self.recalculate_progress(objective_id)
        return removed

    def list_tasks(
        self, objective_id: UUID | str
    ) -> builtins.list[tuple[ObjectiveTaskLink, TaskRecord]]:
        self._require(objective_id)
        return self._objectives.list_tasks(objective_id)

    def recalculate_progress(self, objective_id: UUID | str) -> int:
        pairs = self._objectives.list_tasks(objective_id)
        progress = calculate_objective_progress([task for _, task in pairs])
        self._objectives.update_progress(objective_id, progress, updated_at=utc_now())
        return progress

    def on_task_state_changed(self, task_id: str) -> None:
        """Recalculate progress for all non-terminal objectives linked to task_id."""
        for obj in self._objectives.list_objectives_for_task(task_id):
            if obj.status not in TERMINAL_OBJECTIVE_STATUSES:
                self.recalculate_progress(obj.id)
