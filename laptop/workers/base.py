"""Abstract worker interface and worker registry."""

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


class WorkerError(ValueError):
    """Raised on worker registration, lookup, or parameter validation errors."""


class BaseWorker(ABC):
    """Interface that every domain worker module must implement."""

    name: str
    description: str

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


@dataclass(frozen=True)
class WorkerCapability:
    """Serializable summary of a registered worker."""

    name: str
    description: str
    supported_intents: tuple[str, ...]


class WorkerRegistry:
    """Registry mapping worker names and intents to BaseWorker instances."""

    def __init__(self) -> None:
        self._workers: dict[str, BaseWorker] = {}
        self._intent_index: dict[str, str] = {}

    def register(self, worker: BaseWorker) -> None:
        """Register a worker and index its supported intents."""
        if worker.name in self._workers:
            raise WorkerError(f"Worker '{worker.name}' is already registered")
        intents = worker.supported_intents()
        for intent in intents:
            if intent in self._intent_index:
                existing = self._intent_index[intent]
                raise WorkerError(
                    f"Intent '{intent}' already claimed by worker '{existing}'"
                )
        self._workers[worker.name] = worker
        for intent in intents:
            self._intent_index[intent] = worker.name

    def get(self, name: str) -> BaseWorker:
        """Get a worker by name or raise WorkerError."""
        worker = self._workers.get(name)
        if worker is None:
            raise WorkerError(f"Unknown worker: '{name}'")
        return worker

    def resolve_intent(self, intent: str) -> BaseWorker:
        """Resolve an intent to its responsible worker or raise WorkerError."""
        worker_name = self._intent_index.get(intent)
        if worker_name is None:
            raise WorkerError(f"No worker registered for intent: '{intent}'")
        return self._workers[worker_name]

    def list_capabilities(self) -> list[WorkerCapability]:
        """Return capabilities for all registered workers."""
        return [
            WorkerCapability(
                name=w.name,
                description=w.description,
                supported_intents=w.supported_intents(),
            )
            for w in self._workers.values()
        ]
