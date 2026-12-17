"""SQLite repository for tasks, state history, diagnostics, actions, and results."""

from __future__ import annotations

import json
from datetime import datetime, timezone

from laptop.core.models import (
    ActionResult,
    AutonomyLevel,
    DiagnosticFinding,
    ProposedAction,
    StateHistoryEntry,
    TaskRecord,
    TaskRequest,
    TaskSource,
    VerificationResult,
)
from laptop.core.task_states import TaskState
from laptop.security.permissions import ApprovalStatus, PermissionLevel, utc_now
from laptop.storage.database import Database


def _dt_to_str(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


def _str_to_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class TaskRepository:
    """Persists and reconstructs TaskRecord aggregates in SQLite."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, task: TaskRecord) -> None:
        req = task.request
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                    task_id, request_id, source, intent, transcript,
                    parameters_json, requested_autonomy, timeout_seconds,
                    state, approval_status, worker_name, error_message,
                    verification_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task.task_id,
                    req.request_id,
                    req.source.value,
                    req.intent,
                    req.transcript,
                    json.dumps(req.parameters),
                    req.requested_autonomy.value,
                    req.timeout_seconds,
                    task.state.value,
                    task.approval_status.value,
                    task.worker_name,
                    task.error_message,
                    None,
                    _dt_to_str(task.created_at),
                    _dt_to_str(task.updated_at),
                ),
            )
            for entry in task.history:
                conn.execute(
                    """
                    INSERT INTO task_state_history (task_id, from_state, to_state, timestamp, reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        task.task_id,
                        entry.from_state.value if entry.from_state else None,
                        entry.to_state.value,
                        _dt_to_str(entry.timestamp),
                        entry.reason,
                    ),
                )

    def get_by_request_id(self, request_id: str) -> TaskRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT task_id FROM tasks WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        if row is None:
            return None
        return self.get(str(row["task_id"]))

    def get(self, task_id: str) -> TaskRecord | None:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            if row is None:
                return None

            hist_rows = conn.execute(
                "SELECT * FROM task_state_history WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()
            diag_rows = conn.execute(
                "SELECT * FROM diagnostic_findings WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()
            act_rows = conn.execute(
                "SELECT * FROM proposed_actions WHERE task_id = ? ORDER BY rowid ASC",
                (task_id,),
            ).fetchall()
            res_rows = conn.execute(
                "SELECT * FROM action_results WHERE task_id = ? ORDER BY id ASC",
                (task_id,),
            ).fetchall()

        request = TaskRequest(
            request_id=row["request_id"],
            source=TaskSource(row["source"]),
            intent=row["intent"],
            transcript=row["transcript"],
            parameters=json.loads(row["parameters_json"]),
            requested_autonomy=AutonomyLevel(row["requested_autonomy"]),
            timeout_seconds=int(row["timeout_seconds"]),
        )
        history = [
            StateHistoryEntry(
                from_state=TaskState(h["from_state"]) if h["from_state"] else None,
                to_state=TaskState(h["to_state"]),
                timestamp=_str_to_dt(h["timestamp"]),
                reason=h["reason"],
            )
            for h in hist_rows
        ]
        diagnostics = [
            DiagnosticFinding(
                component=d["component"],
                status=d["status"],
                summary=d["summary"],
                details=json.loads(d["details_json"]),
            )
            for d in diag_rows
        ]
        proposed_actions = [
            ProposedAction(
                action_id=a["action_id"],
                worker_name=a["worker_name"],
                operation_name=a["operation_name"],
                description=a["description"],
                permission_level=PermissionLevel(int(a["permission_level"])),
                argv=tuple(json.loads(a["argv_json"])),
                parameters=json.loads(a["parameters_json"]),
            )
            for a in act_rows
        ]
        action_results = [
            ActionResult(
                action_id=r["action_id"],
                operation_name=r["operation_name"],
                success=bool(r["success"]),
                dry_run=bool(r["dry_run"]),
                exit_code=r["exit_code"],
                stdout=r["stdout"],
                stderr=r["stderr"],
                error=r["error"],
                duration_ms=int(r["duration_ms"]),
            )
            for r in res_rows
        ]
        verification = None
        if row["verification_json"]:
            v_data = json.loads(row["verification_json"])
            verification = VerificationResult(
                verified=bool(v_data["verified"]),
                summary=str(v_data["summary"]),
                checks=tuple(
                    DiagnosticFinding(
                        component=c["component"],
                        status=c["status"],
                        summary=c["summary"],
                        details=c.get("details", {}),
                    )
                    for c in v_data.get("checks", [])
                ),
            )

        return TaskRecord(
            request=request,
            task_id=row["task_id"],
            state=TaskState(row["state"]),
            approval_status=ApprovalStatus(row["approval_status"]),
            worker_name=row["worker_name"],
            created_at=_str_to_dt(row["created_at"]),
            updated_at=_str_to_dt(row["updated_at"]),
            history=history,
            diagnostics=diagnostics,
            proposed_actions=proposed_actions,
            action_results=action_results,
            verification=verification,
            error_message=row["error_message"],
        )

    def save_state(self, task: TaskRecord) -> None:
        """Persist updated task fields and any newly appended history entry."""
        latest = task.history[-1] if task.history else None
        verif_json = None
        if task.verification is not None:
            verif_json = json.dumps(
                {
                    "verified": task.verification.verified,
                    "summary": task.verification.summary,
                    "checks": [
                        {
                            "component": c.component,
                            "status": c.status,
                            "summary": c.summary,
                            "details": c.details,
                        }
                        for c in task.verification.checks
                    ],
                }
            )

        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                UPDATE tasks
                SET state = ?, approval_status = ?, worker_name = ?,
                    error_message = ?, verification_json = ?, updated_at = ?
                WHERE task_id = ?
                """,
                (
                    task.state.value,
                    task.approval_status.value,
                    task.worker_name,
                    task.error_message,
                    verif_json,
                    _dt_to_str(task.updated_at),
                    task.task_id,
                ),
            )
            if latest is not None:
                conn.execute(
                    """
                    INSERT INTO task_state_history (task_id, from_state, to_state, timestamp, reason)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        task.task_id,
                        latest.from_state.value if latest.from_state else None,
                        latest.to_state.value,
                        _dt_to_str(latest.timestamp),
                        latest.reason,
                    ),
                )

    def add_diagnostics(self, task_id: str, findings: list[DiagnosticFinding]) -> None:
        now = _dt_to_str(utc_now())
        with self._db.transaction(immediate=True) as conn:
            for f in findings:
                conn.execute(
                    """
                    INSERT INTO diagnostic_findings
                        (task_id, component, status, summary, details_json, created_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (task_id, f.component, f.status, f.summary, json.dumps(f.details), now),
                )

    def add_proposed_actions(self, task_id: str, actions: list[ProposedAction]) -> None:
        now = _dt_to_str(utc_now())
        with self._db.transaction(immediate=True) as conn:
            for a in actions:
                conn.execute(
                    """
                    INSERT INTO proposed_actions (
                        action_id, task_id, worker_name, operation_name, description,
                        permission_level, argv_json, parameters_json, operation_hash, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        a.action_id,
                        task_id,
                        a.worker_name,
                        a.operation_name,
                        a.description,
                        int(a.permission_level),
                        json.dumps(list(a.argv)),
                        json.dumps(a.parameters),
                        a.operation_hash,
                        now,
                    ),
                )

    def add_action_result(self, task_id: str, result: ActionResult) -> None:
        now = _dt_to_str(utc_now())
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO action_results (
                    task_id, action_id, operation_name, success, dry_run,
                    exit_code, stdout, stderr, error, duration_ms, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    result.action_id,
                    result.operation_name,
                    int(result.success),
                    int(result.dry_run),
                    result.exit_code,
                    result.stdout,
                    result.stderr,
                    result.error,
                    result.duration_ms,
                    now,
                ),
            )
