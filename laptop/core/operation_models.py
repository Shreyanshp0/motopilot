"""Models for predefined, immutable MotoPilot operations."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from laptop.security.permissions import PermissionLevel


class OperationError(ValueError):
    """Raised on invalid operation definitions, unknown operations, or invalid parameters."""


@dataclass(frozen=True)
class ParameterSpec:
    """Strict schema for a single operation parameter."""

    name: str
    param_type: type[str | int | bool]
    required: bool = False
    default: Any = None
    pattern: str | None = None
    allowed_values: tuple[Any, ...] | None = None
    min_value: int | None = None
    max_value: int | None = None

    def validate(self, value: Any) -> Any:
        """Validate a parameter value against type, range, allowed values, and regex pattern."""
        if self.param_type is int and isinstance(value, bool):
            raise OperationError(f"Parameter '{self.name}' must be int, got bool")
        if not isinstance(value, self.param_type):
            raise OperationError(
                f"Parameter '{self.name}' must be {self.param_type.__name__}, "
                f"got {type(value).__name__}"
            )
        if isinstance(value, int) and not isinstance(value, bool):
            if self.min_value is not None and value < self.min_value:
                raise OperationError(
                    f"Parameter '{self.name}' value {value} is below minimum {self.min_value}"
                )
            if self.max_value is not None and value > self.max_value:
                raise OperationError(
                    f"Parameter '{self.name}' value {value} exceeds maximum {self.max_value}"
                )
        if self.allowed_values is not None and value not in self.allowed_values:
            raise OperationError(
                f"Parameter '{self.name}' value {value!r} not in allowed {self.allowed_values!r}"
            )
        if (
            self.pattern is not None
            and isinstance(value, str)
            and re.fullmatch(self.pattern, value) is None
        ):
            raise OperationError(
                f"Parameter '{self.name}' does not match required pattern"
            )
        return value


CommandBuilder = Callable[[dict[str, Any]], tuple[str, ...]]
NativeDiagnosticHandler = Callable[[dict[str, Any]], dict[str, Any]]


@dataclass(frozen=True)
class OperationDefinition:
    """Immutable definition of a trusted, predefined worker operation."""

    operation_id: str
    worker: str
    permission_level: PermissionLevel
    timeout_seconds: int
    requires_approval: bool
    description: str
    command_builder: CommandBuilder | None = None
    native_handler: NativeDiagnosticHandler | None = None
    parameter_specs: tuple[ParameterSpec, ...] = field(default_factory=tuple)
    max_output_bytes: int = 65536

    def __post_init__(self) -> None:
        if not self.operation_id or not self.operation_id.strip():
            raise OperationError("operation_id must be non-empty")
        if not self.worker or not self.worker.strip():
            raise OperationError("worker must be non-empty")
        if self.timeout_seconds <= 0:
            raise OperationError("timeout_seconds must be positive")
        if self.max_output_bytes <= 0:
            raise OperationError("max_output_bytes must be positive")
        if not isinstance(self.permission_level, PermissionLevel):
            raise OperationError("permission_level must be a PermissionLevel")
        if (self.command_builder is None) == (self.native_handler is None):
            raise OperationError(
                "OperationDefinition must define exactly one of command_builder or native_handler"
            )
        if self.native_handler is not None and (
            self.permission_level != PermissionLevel.READ_ONLY or self.requires_approval
        ):
            raise OperationError(
                "Native diagnostic handlers must be READ_ONLY with requires_approval=False"
            )
        if self.permission_level in (
            PermissionLevel.SYSTEM_MODIFICATION,
            PermissionLevel.HIGH_RISK,
        ) and not self.requires_approval:
            raise OperationError(
                f"Level {int(self.permission_level)} operations must have requires_approval=True"
            )
