"""SQLite repository for persistent Objectives and objective-task links."""

from __future__ import annotations

import builtins
import json
import sqlite3
from datetime import UTC, datetime
from uuid import UUID

from laptop.core.models import TaskRecord
from laptop.core.objective_models import (
    ObjectiveConflictError,
    ObjectiveNotFoundError,
    ObjectivePriority,
    ObjectiveRecord,
    ObjectiveStatus,
    ObjectiveTaskLink,
)
from laptop.security.permissions import utc_now
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository


def _dt_to_str(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.astimezone(UTC).isoformat()


def _str_to_dt(raw: str | None) -> datetime | None:
    if raw is None:
        return None
    dt = datetime.fromisoformat(raw)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class ObjectiveRepository:
    """Persists Objectives and their associations with Tasks in SQLite."""

    def __init__(self, db: Database, task_repo: TaskRepository | None = None) -> None:
        self._db = db
        self._task_repo = task_repo or TaskRepository(db)

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ObjectiveRecord:
        created = _str_to_dt(row["created_at"])
        updated = _str_to_dt(row["updated_at"])
        assert created is not None and updated is not None
        return ObjectiveRecord(
            id=UUID(row["id"]),
            title=row["title"],
            description=row["description"],
            status=ObjectiveStatus(row["status"]),
            priority=ObjectivePriority(row["priority"]),
            progress=int(row["progress"]),
            metadata=json.loads(row["metadata_json"]),
            created_at=created,
            updated_at=updated,
            started_at=_str_to_dt(row["started_at"]),
            completed_at=_str_to_dt(row["completed_at"]),
            cancelled_at=_str_to_dt(row["cancelled_at"]),
            failure_reason=row["failure_reason"],
        )

    def create(self, objective: ObjectiveRecord) -> ObjectiveRecord:
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO objectives (
                    id, title, description, status, priority, progress,
                    metadata_json, created_at, updated_at, started_at,
                    completed_at, cancelled_at, failure_reason
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(objective.id),
                    objective.title,
                    objective.description,
                    objective.status.value,
                    objective.priority.value,
                    objective.progress,
                    json.dumps(objective.metadata),
                    _dt_to_str(objective.created_at),
                    _dt_to_str(objective.updated_at),
                    _dt_to_str(objective.started_at),
                    _dt_to_str(objective.completed_at),
                    _dt_to_str(objective.cancelled_at),
                    objective.failure_reason,
                ),
            )
        return objective

    def get_by_id(self, objective_id: UUID | str) -> ObjectiveRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM objectives WHERE id = ?",
                (str(objective_id),),
            ).fetchone()
        return self._row_to_record(row) if row is not None else None

    def list(
        self,
        status: ObjectiveStatus | None = None,
        priority: ObjectivePriority | None = None,
        limit: int = 100,
    ) -> list[ObjectiveRecord]:
        clauses: list[str] = []
        params: list[object] = []
        if status is not None:
            clauses.append("status = ?")
            params.append(status.value)
        if priority is not None:
            clauses.append("priority = ?")
            params.append(priority.value)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(limit, 500)))
        sql = f"SELECT * FROM objectives {where} ORDER BY created_at DESC LIMIT ?"
        with self._db.transaction() as conn:
            rows = conn.execute(sql, tuple(params)).fetchall()
        return [self._row_to_record(r) for r in rows]

    def update(self, objective: ObjectiveRecord) -> ObjectiveRecord:
        with self._db.transaction(immediate=True) as conn:
            cur = conn.execute(
                """
                UPDATE objectives
                SET title = ?, description = ?, status = ?, priority = ?,
                    progress = ?, metadata_json = ?, updated_at = ?,
                    started_at = ?, completed_at = ?, cancelled_at = ?,
                    failure_reason = ?
                WHERE id = ?
                """,
                (
                    objective.title,
                    objective.description,
                    objective.status.value,
                    objective.priority.value,
                    objective.progress,
                    json.dumps(objective.metadata),
                    _dt_to_str(objective.updated_at),
                    _dt_to_str(objective.started_at),
                    _dt_to_str(objective.completed_at),
                    _dt_to_str(objective.cancelled_at),
                    objective.failure_reason,
                    str(objective.id),
                ),
            )
            if cur.rowcount == 0:
                raise ObjectiveNotFoundError(f"Objective not found: {objective.id}")
        return objective

    def change_status(
        self,
        objective_id: UUID | str,
        status: ObjectiveStatus,
        updated_at: datetime | None = None,
    ) -> ObjectiveRecord:
        record = self.get_by_id(objective_id)
        if record is None:
            raise ObjectiveNotFoundError(f"Objective not found: {objective_id}")
        updated = record.model_copy(
            update={"status": status, "updated_at": updated_at or utc_now()}
        )
        return self.update(updated)

    def update_progress(
        self,
        objective_id: UUID | str,
        progress: int,
        updated_at: datetime | None = None,
    ) -> None:
        clamped = max(0, min(100, progress))
        now = _dt_to_str(updated_at or utc_now())
        with self._db.transaction(immediate=True) as conn:
            cur = conn.execute(
                "UPDATE objectives SET progress = ?, updated_at = ? WHERE id = ?",
                (clamped, now, str(objective_id)),
            )
            if cur.rowcount == 0:
                raise ObjectiveNotFoundError(f"Objective not found: {objective_id}")

    def delete(self, objective_id: UUID | str) -> bool:
        """Delete an objective only if it has no attached task history."""
        oid = str(objective_id)
        with self._db.transaction(immediate=True) as conn:
            row = conn.execute(
                "SELECT status FROM objectives WHERE id = ?",
                (oid,),
            ).fetchone()
            if row is None:
                return False
            count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM objective_tasks WHERE objective_id = ?",
                (oid,),
            ).fetchone()
            if count_row is not None and int(count_row["cnt"]) > 0:
                raise ObjectiveConflictError("Cannot delete objective with associated task history")
            if row["status"] not in (
                ObjectiveStatus.PENDING.value,
                ObjectiveStatus.CANCELLED.value,
            ):
                raise ObjectiveConflictError(f"Cannot delete objective in status '{row['status']}'")
            conn.execute("DELETE FROM objectives WHERE id = ?", (oid,))
        return True

    def attach_task(
        self,
        objective_id: UUID | str,
        task_id: str,
        task_order: int | None = None,
    ) -> ObjectiveTaskLink:
        oid = str(objective_id)
        now = utc_now()
        with self._db.transaction(immediate=True) as conn:
            obj_row = conn.execute("SELECT id FROM objectives WHERE id = ?", (oid,)).fetchone()
            if obj_row is None:
                raise ObjectiveNotFoundError(f"Objective not found: {oid}")
            task_row = conn.execute(
                "SELECT task_id FROM tasks WHERE task_id = ?", (task_id,)
            ).fetchone()
            if task_row is None:
                raise ObjectiveNotFoundError(f"Task not found: {task_id}")

            if task_order is None:
                max_row = conn.execute(
                    "SELECT COALESCE(MAX(task_order), 0) AS m FROM objective_tasks "
                    "WHERE objective_id = ?",
                    (oid,),
                ).fetchone()
                resolved_order = int(max_row["m"]) + 1 if max_row is not None else 1
            else:
                resolved_order = task_order

            try:
                conn.execute(
                    """
                    INSERT INTO objective_tasks (objective_id, task_id, task_order, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (oid, task_id, resolved_order, _dt_to_str(now)),
                )
            except sqlite3.IntegrityError as exc:
                raise ObjectiveConflictError(
                    f"Task '{task_id}' is already attached to objective '{oid}'"
                ) from exc

        return ObjectiveTaskLink(
            objective_id=UUID(oid),
            task_id=task_id,
            task_order=resolved_order,
            created_at=now,
        )

    def detach_task(self, objective_id: UUID | str, task_id: str) -> bool:
        with self._db.transaction(immediate=True) as conn:
            cur = conn.execute(
                "DELETE FROM objective_tasks WHERE objective_id = ? AND task_id = ?",
                (str(objective_id), task_id),
            )
            return cur.rowcount > 0

    def list_tasks(
        self, objective_id: UUID | str
    ) -> builtins.list[tuple[ObjectiveTaskLink, TaskRecord]]:
        oid = str(objective_id)
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT objective_id, task_id, task_order, created_at
                FROM objective_tasks
                WHERE objective_id = ?
                ORDER BY task_order ASC, created_at ASC
                """,
                (oid,),
            ).fetchall()

        results: builtins.list[tuple[ObjectiveTaskLink, TaskRecord]] = []
        for r in rows:
            task = self._task_repo.get(str(r["task_id"]))
            if task is None:
                continue
            created = _str_to_dt(r["created_at"])
            assert created is not None
            link = ObjectiveTaskLink(
                objective_id=UUID(r["objective_id"]),
                task_id=str(r["task_id"]),
                task_order=int(r["task_order"]),
                created_at=created,
            )
            results.append((link, task))
        return results

    def list_objectives_for_task(self, task_id: str) -> builtins.list[ObjectiveRecord]:
        with self._db.transaction() as conn:
            rows = conn.execute(
                """
                SELECT o.*
                FROM objectives o
                JOIN objective_tasks ot ON ot.objective_id = o.id
                WHERE ot.task_id = ?
                """,
                (task_id,),
            ).fetchall()
        return [self._row_to_record(r) for r in rows]
