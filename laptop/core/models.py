"""Core domain models for MotoPilot tasks, diagnostics, actions, and verification."""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any

from laptop.core.task_states import TaskState, validate_transition
from laptop.security.permissions import (
    ApprovalStatus,
    PermissionLevel,
    compute_operation_hash,
    utc_now,
)


class TaskSource(str, Enum):
    MOBILE_VOICE = "mobile_voice"
    MOBILE_TEXT = "mobile_text"
    PHONEBOX = "phonebox"
    CLI = "cli"
    API = "api"


class AutonomyLevel(str, Enum):
    DIAGNOSE_ONLY = "diagnose_only"
    DIAGNOSE_AND_PROPOSE = "diagnose_and_propose"
    DIAGNOSE_AND_REPAIR = "diagnose_and_repair"


@dataclass(frozen=True)
class TaskRequest:
    """Structured incoming task request."""

    request_id: str
    source: TaskSource
    intent: str
    transcript: str = ""
    parameters: dict[str, Any] = field(default_factory=dict)
    requested_autonomy: AutonomyLevel = AutonomyLevel.DIAGNOSE_AND_PROPOSE
    timeout_seconds: int = 60


@dataclass(frozen=True)
class StateHistoryEntry:
    """Immutable audit record of a single task state transition."""

    from_state: TaskState | None
    to_state: TaskState
    timestamp: datetime
    reason: str = ""


@dataclass(frozen=True)
class DiagnosticFinding:
    """Structured diagnostic observation produced by a worker."""

    component: str
    status: str  # e.g., "ok", "warning", "error", "unknown"
    summary: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ProposedAction:
    """Predefined worker operation proposed for execution."""

    action_id: str
    worker_name: str
    operation_name: str
    description: str
    permission_level: PermissionLevel
    argv: tuple[str, ...]
    parameters: dict[str, Any] = field(default_factory=dict)

    @property
    def operation_hash(self) -> str:
        """Deterministic hash binding this action's exact operation and arguments."""
        return compute_operation_hash(
            worker_name=self.worker_name,
            operation_name=self.operation_name,
            argv=self.argv,
            parameters=self.parameters,
        )


@dataclass(frozen=True)
class ActionResult:
    """Structured outcome of executing (or dry-running) a ProposedAction."""

    action_id: str
    operation_name: str
    success: bool
    dry_run: bool = False
    exit_code: int | None = None
    stdout: str = ""
    stderr: str = ""
    error: str = ""
    duration_ms: int = 0


@dataclass(frozen=True)
class VerificationResult:
    """Outcome of post-execution verification."""

    verified: bool
    summary: str
    checks: tuple[DiagnosticFinding, ...] = ()


@dataclass
class TaskRecord:
    """Full stateful representation of a MotoPilot task."""

    request: TaskRequest
    task_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    state: TaskState = TaskState.CREATED
    approval_status: ApprovalStatus = ApprovalStatus.NOT_REQUIRED
    worker_name: str | None = None
    created_at: datetime = field(default_factory=utc_now)
    updated_at: datetime = field(default_factory=utc_now)
    history: list[StateHistoryEntry] = field(default_factory=list)
    diagnostics: list[DiagnosticFinding] = field(default_factory=list)
    proposed_actions: list[ProposedAction] = field(default_factory=list)
    action_results: list[ActionResult] = field(default_factory=list)
    verification: VerificationResult | None = None
    error_message: str | None = None

    def __post_init__(self) -> None:
        if not self.history:
            self.history.append(
                StateHistoryEntry(
                    from_state=None,
                    to_state=self.state,
                    timestamp=self.created_at,
                    reason="Task created",
                )
            )

    def transition_to(self, target: TaskState, reason: str = "") -> None:
        """Validate and apply a state transition, recording history."""
        validate_transition(self.state, target)
        now = utc_now()
        self.history.append(
            StateHistoryEntry(
                from_state=self.state,
                to_state=target,
                timestamp=now,
                reason=reason,
            )
        )
        self.state = target
        self.updated_at = now
