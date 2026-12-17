"""Execution models and authorization boundary types."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


class ExecutionError(RuntimeError):
    """Raised on unauthorized or invalid execution attempts."""


@dataclass(frozen=True)
class ExecutionAuthorization:
    """Explicit authorization proof required before running any command or native handler."""

    task_id: str
    action_id: str
    operation_id: str
    operation_hash: str
    argv: tuple[str, ...]
    timeout_seconds: int
    max_output_bytes: int
    dry_run: bool = False
    approval_token_id: str | None = None
    is_native: bool = False
    parameters: dict[str, Any] = field(default_factory=dict)
