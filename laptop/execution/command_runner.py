"""Controlled subprocess runner enforcing argument arrays, timeouts, and bounded output."""

from __future__ import annotations

import subprocess
import time
import uuid

from laptop.core.models import ActionResult
from laptop.core.operation_registry import OperationRegistry
from laptop.execution.execution_models import ExecutionAuthorization, ExecutionError
from laptop.execution.output_capture import start_stream_reader
from laptop.execution.process_manager import ProcessManager


class CommandRunner:
    """Executes only authorized, registered operations without shell interpolation."""

    def __init__(
        self,
        registry: OperationRegistry,
        process_manager: ProcessManager | None = None,
    ) -> None:
        self._registry = registry
        self._process_manager = process_manager or ProcessManager()

    @property
    def process_manager(self) -> ProcessManager:
        return self._process_manager

    def run(
        self,
        auth: ExecutionAuthorization,
        execution_id: str | None = None,
    ) -> ActionResult:
        """Execute an authorized operation. Never accepts shell=True or raw strings."""
        if not isinstance(auth, ExecutionAuthorization):
            raise ExecutionError("Valid ExecutionAuthorization is required")
        # Verify operation still exists in the trusted registry.
        defn = self._registry.get(auth.operation_id)
        if not auth.argv or not isinstance(auth.argv, tuple):
            raise ExecutionError("ExecutionAuthorization.argv must be a non-empty tuple")
        for arg in auth.argv:
            if not isinstance(arg, str) or "\x00" in arg:
                raise ExecutionError("Invalid argument in ExecutionAuthorization.argv")

        if auth.dry_run:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=True,
                dry_run=True,
                exit_code=0,
                stdout=f"[DRY-RUN] Would execute: {' '.join(auth.argv)}",
                stderr="",
                duration_ms=0,
            )

        exec_id = execution_id or str(uuid.uuid4())
        timeout = min(auth.timeout_seconds, defn.timeout_seconds)
        max_bytes = min(auth.max_output_bytes, defn.max_output_bytes)
        start = time.monotonic()

        try:
            proc = subprocess.Popen(
                list(auth.argv),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                shell=False,
                start_new_session=True,
            )
        except FileNotFoundError as exc:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                exit_code=None,
                error=f"Executable not found: {auth.argv[0]} ({exc})",
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except PermissionError as exc:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                exit_code=None,
                error=f"Permission denied executing {auth.argv[0]}: {exc}",
                duration_ms=int((time.monotonic() - start) * 1000),
            )

        self._process_manager.register(exec_id, proc)
        out_buf, out_thread = start_stream_reader(proc.stdout, max_bytes)
        err_buf, err_thread = start_stream_reader(proc.stderr, max_bytes)

        timed_out = False
        cancelled = False
        try:
            proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            self._process_manager.terminate_group(proc)
        finally:
            cancelled = self._process_manager.is_cancelled(exec_id)
            self._process_manager.unregister(exec_id)
            if out_thread is not None:
                out_thread.join(timeout=1.0)
            if err_thread is not None:
                err_thread.join(timeout=1.0)

        duration_ms = int((time.monotonic() - start) * 1000)
        stdout = out_buf.text()
        stderr = err_buf.text()

        if cancelled:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                exit_code=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                error="Execution cancelled",
                duration_ms=duration_ms,
            )

        if timed_out:
            return ActionResult(
                action_id=auth.action_id,
                operation_name=auth.operation_id,
                success=False,
                exit_code=proc.returncode,
                stdout=stdout,
                stderr=stderr,
                error=f"Command timed out after {timeout}s",
                duration_ms=duration_ms,
            )

        return ActionResult(
            action_id=auth.action_id,
            operation_name=auth.operation_id,
            success=(proc.returncode == 0),
            exit_code=proc.returncode,
            stdout=stdout,
            stderr=stderr,
            error="" if proc.returncode == 0 else f"Exited with code {proc.returncode}",
            duration_ms=duration_ms,
        )
