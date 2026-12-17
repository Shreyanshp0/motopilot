"""Unit tests for task state machine and TaskRecord transitions."""

from __future__ import annotations

import unittest

from laptop.core.models import TaskRecord, TaskRequest, TaskSource
from laptop.core.task_states import (
    InvalidStateTransitionError,
    TaskState,
    is_terminal_state,
)


class TestTaskStates(unittest.TestCase):
    def _make_task(self) -> TaskRecord:
        req = TaskRequest(
            request_id="req-001",
            source=TaskSource.MOBILE_VOICE,
            intent="diagnose_bluetooth",
            transcript="Check my Bluetooth",
        )
        return TaskRecord(request=req)

    def test_valid_full_lifecycle(self) -> None:
        task = self._make_task()
        self.assertEqual(task.state, TaskState.CREATED)

        lifecycle = [
            TaskState.VALIDATING,
            TaskState.PLANNING,
            TaskState.DIAGNOSING,
            TaskState.AWAITING_APPROVAL,
            TaskState.EXECUTING,
            TaskState.VERIFYING,
            TaskState.COMPLETED,
        ]
        for next_state in lifecycle:
            task.transition_to(next_state, reason=f"moving to {next_state.value}")

        self.assertEqual(task.state, TaskState.COMPLETED)
        self.assertTrue(is_terminal_state(task.state))
        self.assertEqual(len(task.history), 1 + len(lifecycle))

    def test_illegal_transition_raises(self) -> None:
        task = self._make_task()
        with self.assertRaises(InvalidStateTransitionError):
            task.transition_to(TaskState.EXECUTING)

    def test_terminal_state_blocks_further_transitions(self) -> None:
        task = self._make_task()
        task.transition_to(TaskState.CANCELLED, reason="user cancelled")
        self.assertTrue(is_terminal_state(task.state))
        with self.assertRaises(InvalidStateTransitionError):
            task.transition_to(TaskState.VALIDATING)


if __name__ == "__main__":
    unittest.main()
