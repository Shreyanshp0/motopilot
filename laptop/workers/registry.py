"""Capability-based worker registry with platform and dependency checks."""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from dataclasses import dataclass

from laptop.core.operation_registry import OperationRegistry
from laptop.workers.base import BaseWorker, WorkerCapability, WorkerError


@dataclass(frozen=True)
class _RegisteredEntry:
    worker: BaseWorker
    available: bool
    unavailable_reason: str | None


class WorkerRegistry:
    """Deterministic registry mapping worker IDs and intents to BaseWorker instances."""

    def __init__(
        self,
        platform_name: str | None = None,
        which_fn: Callable[[str], str | None] | None = None,
        operation_registry: OperationRegistry | None = None,
    ) -> None:
        self._platform = platform_name or sys.platform
        self._which = which_fn or shutil.which
        self._operation_registry = operation_registry
        self._entries: dict[str, _RegisteredEntry] = {}
        self._intent_index: dict[str, str] = {}

    def _validate_operations(self, worker: BaseWorker) -> None:
        """Ensure worker's declared operations exactly match OperationRegistry for its worker_id."""
        if self._operation_registry is None:
            return
        declared = set(worker.declared_operations())
        registered = {
            op.operation_id
            for op in self._operation_registry.list_operations(worker=worker.worker_id)
        }
        missing = sorted(declared - registered)
        unexpected = sorted(registered - declared)
        if missing or unexpected:
            raise WorkerError(
                f"Operation registration mismatch for worker '{worker.worker_id}': "
                f"missing={missing}, unexpected={unexpected}"
            )

    def _check_availability(self, worker: BaseWorker) -> tuple[bool, str | None]:
        platforms = worker.supported_platforms()
        if platforms and self._platform not in platforms:
            return False, f"Unsupported platform '{self._platform}'; requires {platforms}"
        missing = [b for b in worker.required_binaries() if self._which(b) is None]
        if missing:
            return False, f"Missing required binaries: {', '.join(missing)}"
        return True, None

    def register(self, worker: BaseWorker, require_available: bool = False) -> None:
        """Register a worker, check platform/dependencies, and index its intents."""
        wid = worker.worker_id
        if wid in self._entries:
            raise WorkerError(f"Worker '{wid}' is already registered")

        intents = worker.supported_intents()
        for intent in intents:
            if intent in self._intent_index:
                existing = self._intent_index[intent]
                raise WorkerError(
                    f"Intent '{intent}' already claimed by worker '{existing}'"
                )

        self._validate_operations(worker)

        available, reason = self._check_availability(worker)
        if require_available and not available:
            raise WorkerError(f"Worker '{wid}' unavailable: {reason}")

        self._entries[wid] = _RegisteredEntry(
            worker=worker,
            available=available,
            unavailable_reason=reason,
        )
        for intent in intents:
            self._intent_index[intent] = wid

    def get(self, name: str) -> BaseWorker:
        """Get a worker by worker_id/name or raise WorkerError."""
        entry = self._entries.get(name)
        if entry is None:
            raise WorkerError(f"Unknown worker: '{name}'")
        return entry.worker

    def is_available(self, name: str) -> bool:
        """Return True if the registered worker is available on this host."""
        entry = self._entries.get(name)
        if entry is None:
            raise WorkerError(f"Unknown worker: '{name}'")
        return entry.available

    def resolve_intent(self, intent: str) -> BaseWorker:
        """Resolve an intent to an available worker or raise WorkerError."""
        wid = self._intent_index.get(intent)
        if wid is None:
            raise WorkerError(f"No worker registered for intent: '{intent}'")
        entry = self._entries[wid]
        if not entry.available:
            raise WorkerError(
                f"Worker '{wid}' is unavailable for intent '{intent}': {entry.unavailable_reason}"
            )
        return entry.worker

    def list_capabilities(self) -> list[WorkerCapability]:
        """Return structured capability metadata for all registered workers."""
        return [
            entry.worker.capabilities(
                available=entry.available,
                unavailable_reason=entry.unavailable_reason,
            )
            for entry in self._entries.values()
        ]

    def match_capabilities(
        self,
        intent: str | None = None,
        available_only: bool = True,
    ) -> list[WorkerCapability]:
        """Filter registered worker capabilities by intent and availability."""
        caps = self.list_capabilities()
        if available_only:
            caps = [c for c in caps if c.available]
        if intent is not None:
            caps = [c for c in caps if intent in c.supported_intents]
        return caps
