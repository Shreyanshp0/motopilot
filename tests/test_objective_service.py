"""Unit tests for ObjectiveService lifecycle, progress calculation, and TaskService hook."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from laptop.core.models import TaskRequest, TaskSource
from laptop.core.objective_models import (
    ObjectiveConflictError,
    ObjectivePriority,
    ObjectiveStatus,
)
from laptop.core.objective_service import ObjectiveService, calculate_objective_progress
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.task_repository import TaskRepository


class TestObjectiveService(unittest.TestCase):
    def _setup(self, tmpdir: str) -> tuple[ObjectiveService, TaskService, Database]:
        db = Database(Path(tmpdir) / "svc.db")
        db.migrate()
        task_repo = TaskRepository(db)
        audit_repo = AuditRepository(db)
        obj_repo = ObjectiveRepository(db, task_repo=task_repo)
        obj_svc = ObjectiveService(obj_repo, task_repo, audit_repo)
        task_svc = TaskService(task_repo, audit_repo, on_state_change=obj_svc.on_task_state_changed)
        return obj_svc, task_svc, db

    def test_valid_and_invalid_lifecycle_transitions(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            obj_svc, _, db = self._setup(tmpdir)
            obj = obj_svc.create("Diagnose Bluetooth", priority=ObjectivePriority.HIGH)
            self.assertEqual(obj.status, ObjectiveStatus.PENDING)

            # Cannot pause or resume before starting
            with self.assertRaises(ObjectiveConflictError):
                obj_svc.pause(obj.id)
            with self.assertRaises(ObjectiveConflictError):
                obj_svc.resume(obj.id)

            active = obj_svc.start(obj.id)
            self.assertEqual(active.status, ObjectiveStatus.ACTIVE)
            self.assertIsNotNone(active.started_at)

            paused = obj_svc.pause(obj.id)
            self.assertEqual(paused.status, ObjectiveStatus.PAUSED)

            resumed = obj_svc.resume(obj.id)
            self.assertEqual(resumed.status, ObjectiveStatus.ACTIVE)

            done = obj_svc.complete(obj.id)
            self.assertEqual(done.status, ObjectiveStatus.COMPLETED)
            self.assertIsNotNone(done.completed_at)

            # Terminal objective rejects further transitions and metadata updates
            with self.assertRaises(ObjectiveConflictError):
                obj_svc.start(obj.id)
            with self.assertRaises(ObjectiveConflictError):
                obj_svc.update_metadata(obj.id, title="Nope")

            # Failure path
            obj2 = obj_svc.create("Failing goal")
            obj_svc.start(obj2.id)
            failed = obj_svc.fail(obj2.id, reason="Adapter missing")
            self.assertEqual(failed.status, ObjectiveStatus.FAILED)
            self.assertEqual(failed.failure_reason, "Adapter missing")
            db.close()

    def test_progress_calculation_and_task_lifecycle_sync(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            obj_svc, task_svc, db = self._setup(tmpdir)
            obj = obj_svc.create("Multi-task goal")
            obj_svc.start(obj.id)

            t1, _ = task_svc.create_or_get(
                TaskRequest(request_id="o-t1", source=TaskSource.API, intent="diagnose_bluetooth")
            )
            t2, _ = task_svc.create_or_get(
                TaskRequest(request_id="o-t2", source=TaskSource.API, intent="check_cpu_usage")
            )
            obj_svc.attach_task(obj.id, t1.task_id)
            obj_svc.attach_task(obj.id, t2.task_id)

            # Move t1 to COMPLETED -> 100, t2 still CREATED -> 0 => avg 50%
            for st in (
                TaskState.VALIDATING,
                TaskState.PLANNING,
                TaskState.DIAGNOSING,
                TaskState.COMPLETED,
            ):
                task_svc.transition(t1, st)

            mid = obj_svc.get(obj.id)
            assert mid is not None
            self.assertEqual(mid.progress, 50)
            # Objective must NOT auto-complete just because t1 completed
            self.assertEqual(mid.status, ObjectiveStatus.ACTIVE)

            # Move t2 to FAILED -> 0 => avg 50%
            task_svc.transition(t2, TaskState.FAILED, reason="boom")
            after_fail = obj_svc.get(obj.id)
            assert after_fail is not None
            self.assertEqual(after_fail.progress, 50)
            self.assertEqual(calculate_objective_progress([]), 0)
            db.close()


if __name__ == "__main__":
    unittest.main()
