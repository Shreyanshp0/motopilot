"""Permission levels, operation hashing, and expiring task-specific approval tokens."""

from __future__ import annotations

import hashlib
import json
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from enum import Enum, IntEnum
from typing import Any


class PermissionLevel(IntEnum):
    """Four-tier security permission levels for MotoPilot operations."""

    READ_ONLY = 0
    SAFE_ALLOWLISTED = 1
    SYSTEM_MODIFICATION = 2
    HIGH_RISK = 3


class ApprovalStatus(str, Enum):
    """Approval lifecycle for a proposed operation."""

    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"


class ApprovalError(ValueError):
    """Raised when an approval token is invalid, expired, mismatched, or already consumed."""


def utc_now() -> datetime:
    """Return current timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def compute_operation_hash(
    worker_name: str,
    operation_name: str,
    argv: tuple[str, ...] | list[str],
    parameters: dict[str, Any] | None = None,
) -> str:
    """Compute a deterministic SHA-256 hash binding an approval to an exact operation."""
    payload = {
        "worker": worker_name,
        "operation": operation_name,
        "argv": list(argv),
        "parameters": parameters or {},
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


@dataclass
class ApprovalToken:
    """Expiring, single-use token bound to a specific task, action, and operation hash."""

    token_id: str
    task_id: str
    action_id: str
    operation_hash: str
    created_at: datetime
    expires_at: datetime
    status: ApprovalStatus = ApprovalStatus.PENDING
    consumed: bool = False
    decided_by: str | None = None
    decided_at: datetime | None = None

    def is_expired(self, now: datetime | None = None) -> bool:
        """Return True if the token has passed its expiration timestamp."""
        current = now or utc_now()
        return current >= self.expires_at


@dataclass
class ApprovalStore:
    """Manages issuing, deciding, and consuming task-specific approval tokens."""

    default_ttl_seconds: int = 300
    _tokens: dict[str, ApprovalToken] = field(default_factory=dict)

    def issue_token(
        self,
        task_id: str,
        action_id: str,
        operation_hash: str,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> ApprovalToken:
        """Create and store a new pending approval token."""
        created = now or utc_now()
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        if ttl <= 0:
            raise ApprovalError("ttl_seconds must be positive")
        token = ApprovalToken(
            token_id=secrets.token_urlsafe(24),
            task_id=task_id,
            action_id=action_id,
            operation_hash=operation_hash,
            created_at=created,
            expires_at=created + timedelta(seconds=ttl),
        )
        self._tokens[token.token_id] = token
        return token

    def get_token(self, token_id: str) -> ApprovalToken:
        """Retrieve a token by ID or raise ApprovalError."""
        token = self._tokens.get(token_id)
        if token is None:
            raise ApprovalError(f"Unknown approval token: {token_id}")
        return token

    def record_decision(
        self,
        token_id: str,
        approved: bool,
        decided_by: str = "user",
        now: datetime | None = None,
    ) -> ApprovalToken:
        """Approve or reject a pending token if it has not expired or been decided."""
        current = now or utc_now()
        token = self.get_token(token_id)
        if token.status != ApprovalStatus.PENDING:
            raise ApprovalError(f"Token {token_id} already finalized with status {token.status}")
        if token.is_expired(current):
            token.status = ApprovalStatus.EXPIRED
            raise ApprovalError(f"Approval token {token_id} has expired")

        token.status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
        token.decided_by = decided_by
        token.decided_at = current
        return token

    def validate_and_consume(
        self,
        token_id: str,
        task_id: str,
        action_id: str,
        operation_hash: str,
        now: datetime | None = None,
    ) -> ApprovalToken:
        """Verify token validity, exact operation binding, and consume it (single-use)."""
        current = now or utc_now()
        token = self.get_token(token_id)

        if token.consumed:
            raise ApprovalError(f"Approval token {token_id} has already been consumed")
        if token.is_expired(current):
            token.status = ApprovalStatus.EXPIRED
            raise ApprovalError(f"Approval token {token_id} has expired")
        if token.status != ApprovalStatus.APPROVED:
            raise ApprovalError(f"Approval token {token_id} is not approved (status={token.status})")
        if token.task_id != task_id or token.action_id != action_id:
            raise ApprovalError("Approval token does not match target task or action")
        if token.operation_hash != operation_hash:
            raise ApprovalError("Approval token operation hash mismatch")

        token.consumed = True
        return token
