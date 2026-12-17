"""SQLite repository for expiring, atomic, single-use approval tokens."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

from laptop.security.permissions import (
    ApprovalError,
    ApprovalStatus,
    ApprovalToken,
    utc_now,
)
from laptop.storage.database import Database


def _dt_to_str(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _str_to_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class ApprovalRepository:
    """Persists approval tokens and enforces atomic single-use consumption."""

    def __init__(self, db: Database, default_ttl_seconds: int = 300) -> None:
        self._db = db
        self._default_ttl_seconds = default_ttl_seconds

    def issue_token(
        self,
        task_id: str,
        action_id: str,
        operation_hash: str,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> ApprovalToken:
        created = now or utc_now()
        ttl = ttl_seconds if ttl_seconds is not None else self._default_ttl_seconds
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
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO approvals (
                    token_id, task_id, action_id, operation_hash,
                    status, consumed, created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                """,
                (
                    token.token_id,
                    token.task_id,
                    token.action_id,
                    token.operation_hash,
                    token.status.value,
                    _dt_to_str(token.created_at),
                    _dt_to_str(token.expires_at),
                ),
            )
        return token

    def _row_to_token(self, row: object, current: datetime | None = None) -> ApprovalToken:
        r = row  # sqlite3.Row
        expires_at = _str_to_dt(r["expires_at"])
        status = ApprovalStatus(r["status"])
        now = current or utc_now()
        if status == ApprovalStatus.PENDING and now >= expires_at:
            status = ApprovalStatus.EXPIRED
        return ApprovalToken(
            token_id=r["token_id"],
            task_id=r["task_id"],
            action_id=r["action_id"],
            operation_hash=r["operation_hash"],
            created_at=_str_to_dt(r["created_at"]),
            expires_at=expires_at,
            status=status,
            consumed=bool(r["consumed"]),
            decided_by=r["decided_by"],
            decided_at=_str_to_dt(r["decided_at"]) if r["decided_at"] else None,
        )

    def get(self, token_id: str, now: datetime | None = None) -> ApprovalToken:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE token_id = ?",
                (token_id,),
            ).fetchone()
        if row is None:
            raise ApprovalError(f"Unknown approval token: {token_id}")
        return self._row_to_token(row, now)

    def list_for_task(self, task_id: str, now: datetime | None = None) -> list[ApprovalToken]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM approvals WHERE task_id = ? ORDER BY created_at ASC",
                (task_id,),
            ).fetchall()
        return [self._row_to_token(r, now) for r in rows]

    def record_decision(
        self,
        token_id: str,
        approved: bool,
        decided_by: str = "user",
        now: datetime | None = None,
    ) -> ApprovalToken:
        current = now or utc_now()
        new_status = ApprovalStatus.APPROVED if approved else ApprovalStatus.REJECTED
        with self._db.transaction(immediate=True) as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE token_id = ?",
                (token_id,),
            ).fetchone()
            if row is None:
                raise ApprovalError(f"Unknown approval token: {token_id}")
            if row["status"] != ApprovalStatus.PENDING.value:
                raise ApprovalError(
                    f"Token {token_id} already finalized with status {row['status']}"
                )
            if current >= _str_to_dt(row["expires_at"]):
                conn.execute(
                    "UPDATE approvals SET status = ? WHERE token_id = ?",
                    (ApprovalStatus.EXPIRED.value, token_id),
                )
                raise ApprovalError(f"Approval token {token_id} has expired")

            conn.execute(
                """
                UPDATE approvals
                SET status = ?, decided_by = ?, decided_at = ?
                WHERE token_id = ? AND status = 'pending'
                """,
                (new_status.value, decided_by, _dt_to_str(current), token_id),
            )
            updated = conn.execute(
                "SELECT * FROM approvals WHERE token_id = ?",
                (token_id,),
            ).fetchone()
        return self._row_to_token(updated, current)

    def validate_and_consume(
        self,
        token_id: str,
        task_id: str,
        action_id: str,
        operation_hash: str,
        now: datetime | None = None,
    ) -> ApprovalToken:
        """Atomically verify and consume an approved token before execution."""
        current = now or utc_now()
        current_str = _dt_to_str(current)
        with self._db.transaction(immediate=True) as conn:
            cur = conn.execute(
                """
                UPDATE approvals
                SET consumed = 1
                WHERE token_id = ?
                  AND task_id = ?
                  AND action_id = ?
                  AND operation_hash = ?
                  AND status = 'approved'
                  AND consumed = 0
                  AND expires_at > ?
                """,
                (token_id, task_id, action_id, operation_hash, current_str),
            )
            if cur.rowcount == 1:
                row = conn.execute(
                    "SELECT * FROM approvals WHERE token_id = ?",
                    (token_id,),
                ).fetchone()
                return self._row_to_token(row, current)

            # Determine exact failure reason without leaking sensitive info.
            row = conn.execute(
                "SELECT * FROM approvals WHERE token_id = ?",
                (token_id,),
            ).fetchone()
            if row is None:
                raise ApprovalError(f"Unknown approval token: {token_id}")
            if bool(row["consumed"]):
                raise ApprovalError(f"Approval token {token_id} has already been consumed")
            if current >= _str_to_dt(row["expires_at"]):
                if row["status"] in (ApprovalStatus.PENDING.value, ApprovalStatus.APPROVED.value):
                    conn.execute(
                        "UPDATE approvals SET status = ? WHERE token_id = ?",
                        (ApprovalStatus.EXPIRED.value, token_id),
                    )
                raise ApprovalError(f"Approval token {token_id} has expired")
            if row["status"] != ApprovalStatus.APPROVED.value:
                raise ApprovalError(
                    f"Approval token {token_id} is not approved (status={row['status']})"
                )
            if row["task_id"] != task_id or row["action_id"] != action_id:
                raise ApprovalError("Approval token does not match target task or action")
            raise ApprovalError("Approval token operation hash mismatch")
