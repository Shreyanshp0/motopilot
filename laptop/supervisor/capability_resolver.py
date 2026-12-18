"""Capability discovery and validation backed by the central WorkerRegistry."""

from __future__ import annotations

from typing import Any

from laptop.supervisor.exceptions import PlanValidationError
from laptop.workers.base import WorkerCapability, WorkerError
from laptop.workers.registry import WorkerRegistry


class CapabilityResolver:
    """Resolves and validates worker capabilities against the application WorkerRegistry."""

    def __init__(self, worker_registry: WorkerRegistry) -> None:
        self._registry = worker_registry

    def list_available_capabilities(self) -> list[WorkerCapability]:
        """Return all currently available worker capabilities."""
        return self._registry.match_capabilities(available_only=True)

    def resolve(self, worker_id: str, intent: str) -> WorkerCapability:
        """Verify worker_id exists, is available, and supports intent."""
        caps = {c.worker_id: c for c in self._registry.list_capabilities()}
        cap = caps.get(worker_id)
        if cap is None:
            raise PlanValidationError(f"Unknown worker '{worker_id}'")
        if not cap.available:
            raise PlanValidationError(
                f"Worker '{worker_id}' is unavailable: {cap.unavailable_reason or 'unknown'}"
            )
        if intent not in cap.supported_intents:
            raise PlanValidationError(f"Worker '{worker_id}' does not support intent '{intent}'")
        return cap

    def validate_step_parameters(
        self, worker_id: str, intent: str, parameters: dict[str, Any]
    ) -> dict[str, Any]:
        """Validate step parameters using the target worker's own parameter validator."""
        self.resolve(worker_id, intent)
        try:
            worker = self._registry.get(worker_id)
            return worker.validate_parameters(intent, parameters)
        except WorkerError as exc:
            raise PlanValidationError(
                f"Invalid parameters for {worker_id}.{intent}: {exc}"
            ) from exc
