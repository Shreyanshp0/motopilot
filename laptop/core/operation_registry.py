"""Trusted registry of predefined, immutable operations."""

from __future__ import annotations

from typing import Any

from laptop.core.operation_models import (
    NativeDiagnosticHandler,
    OperationDefinition,
    OperationError,
)


class OperationRegistry:
    """Central registry mapping operation_id to immutable OperationDefinition."""

    def __init__(self) -> None:
        self._operations: dict[str, OperationDefinition] = {}
        self._frozen: bool = False

    def freeze(self) -> None:
        """Prevent any further registrations after startup."""
        self._frozen = True

    @property
    def is_frozen(self) -> bool:
        return self._frozen

    def register(self, definition: OperationDefinition) -> None:
        """Register an immutable operation definition."""
        if self._frozen:
            raise OperationError("OperationRegistry is frozen; cannot register new operations")
        if definition.operation_id in self._operations:
            raise OperationError(
                f"Duplicate operation_id: '{definition.operation_id}'"
            )
        self._operations[definition.operation_id] = definition

    def get(self, operation_id: str) -> OperationDefinition:
        """Return an OperationDefinition or raise OperationError if unknown."""
        defn = self._operations.get(operation_id)
        if defn is None:
            raise OperationError(f"Unknown operation: '{operation_id}'")
        return defn

    def list_operations(self, worker: str | None = None) -> tuple[OperationDefinition, ...]:
        """Return registered operations, optionally filtered by worker."""
        if worker is not None:
            return tuple(op for op in self._operations.values() if op.worker == worker)
        return tuple(self._operations.values())

    def validate_parameters(
        self, operation_id: str, parameters: dict[str, Any] | None
    ) -> dict[str, Any]:
        """Validate parameters against the operation's ParameterSpecs."""
        defn = self.get(operation_id)
        raw = parameters or {}
        if not isinstance(raw, dict):
            raise OperationError("parameters must be a dictionary")

        specs_by_name = {spec.name: spec for spec in defn.parameter_specs}
        unknown_keys = set(raw.keys()) - set(specs_by_name.keys())
        if unknown_keys:
            raise OperationError(
                f"Unknown parameters for '{operation_id}': {sorted(unknown_keys)}"
            )

        validated: dict[str, Any] = {}
        for spec in defn.parameter_specs:
            if spec.name in raw:
                validated[spec.name] = spec.validate(raw[spec.name])
            elif spec.required:
                raise OperationError(
                    f"Missing required parameter '{spec.name}' for '{operation_id}'"
                )
            elif spec.default is not None:
                validated[spec.name] = spec.default
        return validated

    def build_command(
        self, operation_id: str, parameters: dict[str, Any] | None = None
    ) -> tuple[OperationDefinition, dict[str, Any], tuple[str, ...]]:
        """Validate parameters and build a trusted argument array."""
        defn = self.get(operation_id)
        if defn.command_builder is None:
            raise OperationError(f"Operation '{operation_id}' is a native handler, not a command")
        validated = self.validate_parameters(operation_id, parameters)
        argv = defn.command_builder(validated)
        if not isinstance(argv, tuple) or not argv:
            raise OperationError(
                f"Command builder for '{operation_id}' must return a non-empty tuple"
            )
        for arg in argv:
            if not isinstance(arg, str) or not arg or "\x00" in arg:
                raise OperationError(
                    f"Invalid command argument generated for '{operation_id}'"
                )
        return defn, validated, argv

    def resolve_native_handler(
        self, operation_id: str, parameters: dict[str, Any] | None = None
    ) -> tuple[OperationDefinition, dict[str, Any], NativeDiagnosticHandler]:
        """Validate parameters and return the trusted native diagnostic handler."""
        defn = self.get(operation_id)
        if defn.native_handler is None:
            raise OperationError(f"Operation '{operation_id}' is not a native diagnostic handler")
        validated = self.validate_parameters(operation_id, parameters)
        return defn, validated, defn.native_handler
