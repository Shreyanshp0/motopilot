"""Task lifecycle state machine and transition validation."""

from __future__ import annotations

from enum import Enum


class TaskState(str, Enum):
    """Canonical states for a MotoPilot task."""

    CREATED = "CREATED"
    VALIDATING = "VALIDATING"
    PLANNING = "PLANNING"
    DIAGNOSING = "DIAGNOSING"
    AWAITING_APPROVAL = "AWAITING_APPROVAL"
    EXECUTING = "EXECUTING"
    VERIFYING = "VERIFYING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REQUIRES_MANUAL_INTERVENTION = "REQUIRES_MANUAL_INTERVENTION"


TERMINAL_STATES: frozenset[TaskState] = frozenset(
    {
        TaskState.COMPLETED,
        TaskState.FAILED,
        TaskState.CANCELLED,
        TaskState.REQUIRES_MANUAL_INTERVENTION,
    }
)

ALLOWED_TRANSITIONS: dict[TaskState, frozenset[TaskState]] = {
    TaskState.CREATED: frozenset(
        {
            TaskState.VALIDATING,
            TaskState.CANCELLED,
            TaskState.FAILED,
        }
    ),
    TaskState.VALIDATING: frozenset(
        {
            TaskState.PLANNING,
            TaskState.CANCELLED,
            TaskState.FAILED,
        }
    ),
    TaskState.PLANNING: frozenset(
        {
            TaskState.DIAGNOSING,
            TaskState.AWAITING_APPROVAL,
            TaskState.EXECUTING,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.REQUIRES_MANUAL_INTERVENTION,
        }
    ),
    TaskState.DIAGNOSING: frozenset(
        {
            TaskState.AWAITING_APPROVAL,
            TaskState.EXECUTING,
            TaskState.VERIFYING,
            TaskState.COMPLETED,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.REQUIRES_MANUAL_INTERVENTION,
        }
    ),
    TaskState.AWAITING_APPROVAL: frozenset(
        {
            TaskState.EXECUTING,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.REQUIRES_MANUAL_INTERVENTION,
        }
    ),
    TaskState.EXECUTING: frozenset(
        {
            TaskState.VERIFYING,
            TaskState.CANCELLED,
            TaskState.FAILED,
            TaskState.REQUIRES_MANUAL_INTERVENTION,
        }
    ),
    TaskState.VERIFYING: frozenset(
        {
            TaskState.COMPLETED,
            TaskState.FAILED,
            TaskState.REQUIRES_MANUAL_INTERVENTION,
            TaskState.CANCELLED,
        }
    ),
    TaskState.COMPLETED: frozenset(),
    TaskState.FAILED: frozenset(),
    TaskState.CANCELLED: frozenset(),
    TaskState.REQUIRES_MANUAL_INTERVENTION: frozenset(),
}


class InvalidStateTransitionError(ValueError):
    """Raised when attempting an illegal task state transition."""


def is_terminal_state(state: TaskState) -> bool:
    """Return True if no further transitions are allowed from this state."""
    return state in TERMINAL_STATES


def validate_transition(current: TaskState, target: TaskState) -> None:
    """Raise InvalidStateTransitionError if current -> target is not permitted."""
    allowed = ALLOWED_TRANSITIONS.get(current, frozenset())
    if target not in allowed:
        raise InvalidStateTransitionError(
            f"Illegal task state transition: {current.value} -> {target.value}"
        )
