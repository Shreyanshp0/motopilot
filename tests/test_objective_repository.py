"""Unit tests for ObjectiveRepository and SQLite persistence."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from laptop.core.models import TaskRecord, TaskRequest, TaskSource
from laptop.core.objective_models import (
    ObjectiveConflictError,
    ObjectiveNotFoundError,
    ObjectivePriority,
    ObjectiveRecord,
    ObjectiveStatus,
)
from laptop.storage.database import Database
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.task_repository import TaskRepository


class TestObjectiveRepository(unittest.TestCase):
    def _make_task(self, req_id: str) -> TaskRecord:
        return TaskRecord(
            request=TaskRequest(
                request_id=req_id,
                source=TaskSource.API,
                intent="diagnose_bluetooth",
            )
        )

    def test_crud_filtering_and_restart_persistence(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = Path(tmpdir) / "obj.db"
            db1 = Database(db_path)
            db1.migrate()
            repo1 = ObjectiveRepository(db1)

            obj = ObjectiveRecord(
                title="Fix Bluetooth",
                description="Diagnose and repair",
                priority=ObjectivePriority.HIGH,
                metadata={"area": "connectivity"},
            )
            repo1.create(obj)
            loaded = repo1.get_by_id(obj.id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.title, "Fix Bluetooth")
            self.assertEqual(loaded.priority, ObjectivePriority.HIGH)

            # Filter listing
            self.assertEqual(len(repo1.list(status=ObjectiveStatus.PENDING)), 1)
            self.assertEqual(len(repo1.list(status=ObjectiveStatus.ACTIVE)), 0)
            db1.close()

            # Reopen fresh Database (restart simulation)
            db2 = Database(db_path)
            repo2 = ObjectiveRepository(db2)
            persisted = repo2.get_by_id(obj.id)
            self.assertIsNotNone(persisted)
            assert persisted is not None
            self.assertEqual(persisted.metadata, {"area": "connectivity"})
            db2.close()

    def test_task_association_duplicates_fk_and_safe_delete(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(Path(tmpdir) / "obj_tasks.db")
            db.migrate()
            tasks = TaskRepository(db)
            repo = ObjectiveRepository(db, task_repo=tasks)

            obj = ObjectiveRecord(title="Goal A")
            repo.create(obj)
            t1 = self._make_task("r1")
            t2 = self._make_task("r2")
            tasks.create(t1)
            tasks.create(t2)

            link1 = repo.attach_task(obj.id, t1.task_id)
            link2 = repo.attach_task(obj.id, t2.task_id)
            self.assertEqual(link1.task_order, 1)
            self.assertEqual(link2.task_order, 2)

            # Duplicate association rejected
            with self.assertRaises(ObjectiveConflictError):
                repo.attach_task(obj.id, t1.task_id)

            # Missing task or objective rejected
            with self.assertRaises(ObjectiveNotFoundError):
                repo.attach_task(obj.id, "nonexistent-task")
            with self.assertRaises(ObjectiveNotFoundError):
                repo.attach_task(uuid4(), t1.task_id)

            # Cannot delete objective with attached task history
            with self.assertRaises(ObjectiveConflictError):
                repo.delete(obj.id)

            # Detach allows deletion when pending
            self.assertTrue(repo.detach_task(obj.id, t1.task_id))
            self.assertTrue(repo.detach_task(obj.id, t2.task_id))
            self.assertTrue(repo.delete(obj.id))
            self.assertIsNone(repo.get_by_id(obj.id))
            db.close()


if __name__ == "__main__":
    unittest.main()
