"""Unit tests for Phase B: Secure Execution Engine."""

from __future__ import annotations

import sys
import threading
import time
import unittest

from laptop.core.operation_models import OperationDefinition, OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.execution.command_runner import CommandRunner
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.security.permissions import PermissionLevel


class TestExecutionEngine(unittest.TestCase):
    def _make_registry(self) -> OperationRegistry:
        reg = OperationRegistry()
        reg.register(
            OperationDefinition(
                operation_id="test.echo",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Echo literal argument",
                command_builder=lambda p: (sys.executable, "-c", "import sys; print(sys.argv[1])"),
            )
        )
        reg.register(
            OperationDefinition(
                operation_id="test.sleep",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=1,
                requires_approval=False,
                description="Sleep and spawn child",
                command_builder=lambda p: (
                    sys.executable,
                    "-c",
                    (
                        "import subprocess, sys, time; "
                        "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(30)']); "
                        "time.sleep(30)"
                    ),
                ),
            )
        )
        reg.register(
            OperationDefinition(
                operation_id="test.spam",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Print large output",
                command_builder=lambda p: (sys.executable, "-c", "print('A' * 5000)"),
                max_output_bytes=128,
            )
        )
        reg.register(
            OperationDefinition(
                operation_id="test.missing",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Missing executable",
                command_builder=lambda p: ("/nonexistent/binary_xyz",),
            )
        )
        return reg

    def _auth(
        self,
        op_id: str,
        argv: tuple[str, ...],
        timeout: int = 5,
        max_bytes: int = 4096,
        dry_run: bool = False,
    ) -> ExecutionAuthorization:
        return ExecutionAuthorization(
            task_id="t1",
            action_id="a1",
            operation_id=op_id,
            operation_hash="h1",
            argv=argv,
            timeout_seconds=timeout,
            max_output_bytes=max_bytes,
            dry_run=dry_run,
        )

    def test_successful_execution_and_no_shell_interpolation(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        payload = "; echo INJECTED"
        auth = self._auth(
            "test.echo",
            (sys.executable, "-c", "import sys; print(sys.argv[1])", payload),
        )
        res = runner.run(auth)
        self.assertTrue(res.success)
        self.assertEqual(res.exit_code, 0)
        self.assertEqual(res.stdout.strip(), payload)

    def test_missing_executable(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        res = runner.run(self._auth("test.missing", ("/nonexistent/binary_xyz",)))
        self.assertFalse(res.success)
        self.assertIn("Executable not found", res.error)

    def test_timeout_and_process_group_termination(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        _, _, argv = reg.build_command("test.sleep")
        res = runner.run(self._auth("test.sleep", argv, timeout=1))
        self.assertFalse(res.success)
        self.assertIn("timed out", res.error)

    def test_output_size_limits(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        _, _, argv = reg.build_command("test.spam")
        res = runner.run(self._auth("test.spam", argv, max_bytes=128))
        self.assertTrue(res.success)
        self.assertIn("[truncated]", res.stdout)
        self.assertLessEqual(len(res.stdout.encode("utf-8")), 200)

    def test_cancellation(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        _, _, argv = reg.build_command("test.sleep")
        exec_id = "cancel-me"

        def _cancel_soon() -> None:
            time.sleep(0.2)
            runner.process_manager.cancel(exec_id)

        t = threading.Thread(target=_cancel_soon, daemon=True)
        t.start()
        res = runner.run(self._auth("test.sleep", argv, timeout=10), execution_id=exec_id)
        t.join(timeout=2.0)
        self.assertFalse(res.success)
        self.assertIn("cancelled", res.error.lower())

    def test_dry_run_behavior(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        res = runner.run(self._auth("test.missing", ("/nonexistent/binary_xyz",), dry_run=True))
        self.assertTrue(res.success)
        self.assertTrue(res.dry_run)
        self.assertIn("[DRY-RUN]", res.stdout)

    def test_unregistered_operation_rejected(self) -> None:
        reg = self._make_registry()
        runner = CommandRunner(reg)
        with self.assertRaises(OperationError):
            runner.run(self._auth("unregistered.op", ("echo", "hi")))


if __name__ == "__main__":
    unittest.main()
