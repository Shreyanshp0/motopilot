"""Unit tests for Phase C: SQLite persistence, transactions, and atomic approvals."""

from __future__ import annotations

import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    TaskRequest,
    TaskSource,
)
from laptop.core.task_states import TaskState
from laptop.security.permissions import ApprovalError, ApprovalStatus, PermissionLevel
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository


class TestPersistence(unittest.TestCase):
    def _make_task(self, request_id: str = "req-db-1") -> TaskRecord:
        return TaskRecord(
            request=TaskRequest(
                request_id=request_id,
                source=TaskSource.API,
                intent="diagnose_bluetooth",
                transcript="check bt",
            )
        )

    def test_task_and_audit_survive_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "motopilot.db"
            db1 = Database(db_file)
            db1.migrate()
            tasks1 = TaskRepository(db1)
            audit1 = AuditRepository(db1)

            task = self._make_task()
            tasks1.create(task)
            task.transition_to(TaskState.VALIDATING, reason="validating")
            tasks1.save_state(task)
            tasks1.add_diagnostics(
                task.task_id,
                [DiagnosticFinding(component="bt", status="ok", summary="Adapter up")],
            )
            action = ProposedAction(
                action_id="act-1",
                worker_name="bluetooth",
                operation_name="bluetooth.service.status",
                description="status",
                permission_level=PermissionLevel.READ_ONLY,
                argv=("systemctl", "status", "bluetooth"),
            )
            tasks1.add_proposed_actions(task.task_id, [action])
            tasks1.add_action_result(
                task.task_id,
                ActionResult(
                    action_id="act-1",
                    operation_name="bluetooth.service.status",
                    success=True,
                    exit_code=0,
                ),
            )
            audit1.record("task.created", "api", task.task_id, {"intent": "diagnose_bluetooth"})
            db1.close()

            # Reopen fresh Database instance (simulating restart)
            db2 = Database(db_file)
            tasks2 = TaskRepository(db2)
            audit2 = AuditRepository(db2)
            loaded = tasks2.get(task.task_id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.state, TaskState.VALIDATING)
            self.assertEqual(len(loaded.history), 2)
            self.assertEqual(len(loaded.diagnostics), 1)
            self.assertEqual(len(loaded.proposed_actions), 1)
            self.assertEqual(len(loaded.action_results), 1)

            events = audit2.list_for_task(task.task_id)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].event_type, "task.created")
            db2.close()

    def test_approval_survives_restart_and_expired_stays_invalid(self) -> None:
        t0 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmpdir:
            db_file = Path(tmpdir) / "motopilot.db"
            db1 = Database(db_file)
            db1.migrate()
            tasks1 = TaskRepository(db1)
            approvals1 = ApprovalRepository(db1, default_ttl_seconds=30)

            task = self._make_task()
            tasks1.create(task)
            token = approvals1.issue_token(task.task_id, "act-1", "hash-1", now=t0)
            approvals1.record_decision(token.token_id, approved=True, now=t0 + timedelta(seconds=1))
            db1.close()

            db2 = Database(db_file)
            approvals2 = ApprovalRepository(db2)
            loaded = approvals2.get(token.token_id, now=t0 + timedelta(seconds=2))
            self.assertEqual(loaded.status, ApprovalStatus.APPROVED)

            with self.assertRaises(ApprovalError):
                approvals2.validate_and_consume(
                    token.token_id,
                    task.task_id,
                    "act-1",
                    "hash-1",
                    now=t0 + timedelta(seconds=31),
                )
            db2.close()

    def test_concurrent_approval_consumption_single_winner(self) -> None:
        t0 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(Path(tmpdir) / "motopilot.db")
            db.migrate()
            tasks = TaskRepository(db)
            approvals = ApprovalRepository(db, default_ttl_seconds=120)

            task = self._make_task()
            tasks.create(task)
            token = approvals.issue_token(task.task_id, "act-1", "hash-1", now=t0)
            approvals.record_decision(token.token_id, approved=True, now=t0 + timedelta(seconds=1))

            successes = 0
            failures = 0
            lock = threading.Lock()

            def _attempt() -> None:
                nonlocal successes, failures
                try:
                    approvals.validate_and_consume(
                        token.token_id,
                        task.task_id,
                        "act-1",
                        "hash-1",
                        now=t0 + timedelta(seconds=5),
                    )
                    with lock:
                        successes += 1
                except ApprovalError:
                    with lock:
                        failures += 1

            threads = [threading.Thread(target=_attempt) for _ in range(8)]
            for th in threads:
                th.start()
            for th in threads:
                th.join()

            self.assertEqual(successes, 1)
            self.assertEqual(failures, 7)
            db.close()

    def test_foreign_key_and_transaction_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(Path(tmpdir) / "motopilot.db")
            db.migrate()
            approvals = ApprovalRepository(db)
            # Foreign key must reject issuing approval for nonexistent task_id
            with self.assertRaises(sqlite3.IntegrityError):
                approvals.issue_token("nonexistent-task", "act-1", "hash-1")

            # Transaction rollback must undo partial writes
            tasks = TaskRepository(db)
            task = self._make_task("req-rollback")
            try:
                with db.transaction(immediate=True) as conn:
                    conn.execute(
                        """
                        INSERT INTO tasks (
                            task_id, request_id, source, intent, transcript,
                            parameters_json, requested_autonomy, timeout_seconds,
                            state, approval_status, created_at, updated_at
                        ) VALUES (?, ?, 'api', 'x', '', '{}', 'diagnose_only', 10,
                                  'CREATED', 'not_required', '2026-01-01T00:00:00+00:00',
                                  '2026-01-01T00:00:00+00:00')
                        """,
                        (task.task_id, task.request.request_id),
                    )
                    raise RuntimeError("Simulated failure")
            except RuntimeError:
                pass

            self.assertIsNone(tasks.get(task.task_id))
            db.close()


if __name__ == "__main__":
    unittest.main()
