"""Abstract worker contract and capability metadata."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.security.permissions import PermissionLevel


class WorkerError(ValueError):
    """Raised on worker registration, lookup, availability, or parameter validation errors."""


@dataclass(frozen=True)
class WorkerCapability:
    """Structured metadata describing a registered worker's capabilities and availability."""

    name: str
    description: str
    supported_intents: tuple[str, ...]
    worker_id: str = ""
    operation_ids: tuple[str, ...] = ()
    required_permissions: tuple[PermissionLevel, ...] = (PermissionLevel.READ_ONLY,)
    supported_platforms: tuple[str, ...] = ("linux",)
    required_binaries: tuple[str, ...] = ()
    available: bool = True
    unavailable_reason: str | None = None

    def __post_init__(self) -> None:
        if not self.worker_id:
            object.__setattr__(self, "worker_id", self.name)


class BaseWorker(ABC):
    """Interface that every domain/subsystem worker module must implement."""

    name: str
    description: str

    @property
    def worker_id(self) -> str:
        """Stable unique identifier for this worker."""
        return self.name

    def supported_platforms(self) -> tuple[str, ...]:
        """Platforms supported by this worker (e.g., ('linux',))."""
        return ("linux",)

    def required_binaries(self) -> tuple[str, ...]:
        """External executables required for this worker's operations."""
        return ()

    def declared_operations(self) -> tuple[str, ...]:
        """Operation IDs registered and used by this worker."""
        return ()

    def required_permissions(self) -> tuple[PermissionLevel, ...]:
        """Permission levels this worker may request."""
        return (PermissionLevel.READ_ONLY,)

    def capabilities(
        self,
        available: bool = True,
        unavailable_reason: str | None = None,
    ) -> WorkerCapability:
        """Return structured capability metadata for discovery and API exposure."""
        return WorkerCapability(
            worker_id=self.worker_id,
            name=self.name,
            description=self.description,
            supported_intents=self.supported_intents(),
            operation_ids=self.declared_operations(),
            required_permissions=self.required_permissions(),
            supported_platforms=self.supported_platforms(),
            required_binaries=self.required_binaries(),
            available=available,
            unavailable_reason=unavailable_reason,
        )

    def can_handle(self, intent: str) -> bool:
        """Return True if this worker handles the given intent."""
        return intent in self.supported_intents()

    @abstractmethod
    def supported_intents(self) -> tuple[str, ...]:
        """Return intent identifiers handled by this worker."""

    @abstractmethod
    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize parameters for the given intent."""

    @abstractmethod
    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        """Perform read-only diagnostics and return structured findings."""

    @abstractmethod
    def propose_actions(
        self,
        task: TaskRecord,
        findings: list[DiagnosticFinding],
    ) -> list[ProposedAction]:
        """Propose predefined actions based on diagnostic findings."""

    def plan(
        self,
        task: TaskRecord,
        findings: list[DiagnosticFinding],
    ) -> list[ProposedAction]:
        """Plan actions for a task given diagnostic context."""
        return self.propose_actions(task, findings)

    @abstractmethod
    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        """Execute an authorized predefined action (or simulate if dry_run=True)."""

    @abstractmethod
    def verify(
        self,
        task: TaskRecord,
        results: list[ActionResult],
    ) -> VerificationResult:
        """Verify system state after action execution."""

    def rollback(
        self,
        task: TaskRecord,
        action: ProposedAction,
        result: ActionResult,
    ) -> ActionResult | None:
        """Optional safe inverse for an executed action; None when no safe rollback exists."""
        return None


from laptop.workers.registry import WorkerRegistry

__all__ = ["BaseWorker", "WorkerCapability", "WorkerError", "WorkerRegistry"]
