"""Pydantic domain models and state transitions for persistent Objectives."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from laptop.security.permissions import utc_now


class ObjectiveStatus(str, Enum):
    PENDING = "pending"
    ACTIVE = "active"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ObjectivePriority(str, Enum):
    LOW = "low"
    NORMAL = "normal"
    HIGH = "high"
    CRITICAL = "critical"


TERMINAL_OBJECTIVE_STATUSES: frozenset[ObjectiveStatus] = frozenset(
    {
        ObjectiveStatus.COMPLETED,
        ObjectiveStatus.FAILED,
        ObjectiveStatus.CANCELLED,
    }
)

ALLOWED_OBJECTIVE_TRANSITIONS: dict[ObjectiveStatus, frozenset[ObjectiveStatus]] = {
    ObjectiveStatus.PENDING: frozenset(
        {ObjectiveStatus.ACTIVE, ObjectiveStatus.CANCELLED, ObjectiveStatus.FAILED}
    ),
    ObjectiveStatus.ACTIVE: frozenset(
        {
            ObjectiveStatus.PAUSED,
            ObjectiveStatus.COMPLETED,
            ObjectiveStatus.FAILED,
            ObjectiveStatus.CANCELLED,
        }
    ),
    ObjectiveStatus.PAUSED: frozenset(
        {ObjectiveStatus.ACTIVE, ObjectiveStatus.CANCELLED, ObjectiveStatus.FAILED}
    ),
    ObjectiveStatus.COMPLETED: frozenset(),
    ObjectiveStatus.FAILED: frozenset(),
    ObjectiveStatus.CANCELLED: frozenset(),
}


class ObjectiveError(ValueError):
    """Base error for objective validation, state transition, and lookup failures."""


class ObjectiveNotFoundError(ObjectiveError):
    """Raised when an objective or associated task does not exist."""


class ObjectiveConflictError(ObjectiveError):
    """Raised on invalid state transitions or duplicate objective-task associations."""


def validate_objective_transition(current: ObjectiveStatus, target: ObjectiveStatus) -> None:
    """Raise ObjectiveConflictError if current -> target is not allowed."""
    allowed = ALLOWED_OBJECTIVE_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise ObjectiveConflictError(
            f"Illegal objective transition: {current.value} -> {target.value}"
        )


class ObjectiveRecord(BaseModel):
    """Persistent user-defined goal coordinating one or more Tasks."""

    model_config = ConfigDict(extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    title: str = Field(..., min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=2048)
    status: ObjectiveStatus = ObjectiveStatus.PENDING
    priority: ObjectivePriority = ObjectivePriority.NORMAL
    progress: int = Field(default=0, ge=0, le=100)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    cancelled_at: datetime | None = None
    failure_reason: str | None = Field(default=None, max_length=1024)


class ObjectiveTaskLink(BaseModel):
    """Persistent association between an Objective and an existing Task."""

    model_config = ConfigDict(extra="forbid")

    objective_id: UUID
    task_id: str
    task_order: int = Field(..., ge=1)
    created_at: datetime
