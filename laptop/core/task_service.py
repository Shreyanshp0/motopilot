"""Task lifecycle persistence and event subscription service."""

from __future__ import annotations

import queue
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any

from laptop.core.models import TaskRecord, TaskRequest
from laptop.core.task_states import TaskState
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.task_repository import TaskRepository


@dataclass(frozen=True)
class TaskEvent:
    task_id: str
    event_type: str
    state: str
    payload: dict[str, Any]


class TaskService:
    """Manages task creation, deduplication, state persistence, and event streaming."""

    def __init__(
        self,
        task_repo: TaskRepository,
        audit_repo: AuditRepository,
        on_state_change: Callable[[str], None] | None = None,
    ) -> None:
        self._tasks = task_repo
        self._audit = audit_repo
        self._on_state_change = on_state_change
        self._lock = threading.Lock()
        self._subscribers: dict[str, list[queue.Queue[TaskEvent]]] = {}

    def create_or_get(self, request: TaskRequest) -> tuple[TaskRecord, bool]:
        """Create a new task or return existing one for duplicate request_id."""
        existing = self._tasks.get_by_request_id(request.request_id)
        if existing is not None:
            return existing, False
        record = TaskRecord(request=request)
        self._tasks.create(record)
        self._audit.record(
            event_type="task.created",
            actor=request.source.value,
            task_id=record.task_id,
            details={"request_id": request.request_id, "intent": request.intent},
        )
        self.publish(record.task_id, "task.created", record.state, {"intent": request.intent})
        return record, True

    def get(self, task_id: str) -> TaskRecord | None:
        return self._tasks.get(task_id)

    def transition(self, task: TaskRecord, target: TaskState, reason: str = "") -> None:
        task.transition_to(target, reason=reason)
        self._tasks.save_state(task)
        self._audit.record(
            event_type="task.state_changed",
            actor="orchestrator",
            task_id=task.task_id,
            details={"state": target.value, "reason": reason},
        )
        self.publish(task.task_id, "task.state_changed", target, {"reason": reason})
        if self._on_state_change is not None:
            self._on_state_change(task.task_id)

    def publish(
        self, task_id: str, event_type: str, state: TaskState, payload: dict[str, Any]
    ) -> None:
        event = TaskEvent(
            task_id=task_id,
            event_type=event_type,
            state=state.value,
            payload=payload,
        )
        with self._lock:
            subs = list(self._subscribers.get(task_id, []))
        for q in subs:
            try:
                q.put_nowait(event)
            except queue.Full:
                pass

    @contextmanager
    def subscribe(self, task_id: str) -> Iterator[queue.Queue[TaskEvent]]:
        q: queue.Queue[TaskEvent] = queue.Queue(maxsize=100)
        with self._lock:
            self._subscribers.setdefault(task_id, []).append(q)
        try:
            yield q
        finally:
            with self._lock:
                subs = self._subscribers.get(task_id, [])
                if q in subs:
                    subs.remove(q)
                if not subs:
                    self._subscribers.pop(task_id, None)
