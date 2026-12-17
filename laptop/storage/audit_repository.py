"""SQLite repository for structured security and execution audit events."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from laptop.security.permissions import utc_now
from laptop.storage.database import Database


@dataclass(frozen=True)
class AuditEvent:
    event_type: str
    actor: str
    task_id: str | None = None
    details: dict[str, Any] | None = None
    created_at: datetime | None = None


class AuditRepository:
    """Appends and queries immutable audit events."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def record(
        self,
        event_type: str,
        actor: str,
        task_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        now = utc_now().isoformat()
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO audit_events (task_id, event_type, actor, details_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (task_id, event_type, actor, json.dumps(details or {}), now),
            )

    def list_for_task(self, task_id: str) -> list[AuditEvent]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()
        return [
            AuditEvent(
                event_type=r["event_type"],
                actor=r["actor"],
                task_id=r["task_id"],
                details=json.loads(r["details_json"]),
                created_at=datetime.fromisoformat(r["created_at"]),
            )
            for r in rows
        ]
