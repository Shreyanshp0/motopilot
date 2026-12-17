"""Isolated process-based runner for trusted native diagnostic handlers."""

from __future__ import annotations

import importlib
import multiprocessing as mp
import os
import signal
import threading
import time
import uuid
from dataclasses import dataclass
from multiprocessing.connection import Connection
from multiprocessing.context import SpawnProcess
from typing import Any

from laptop.core.models import ActionResult
from laptop.core.operation_models import OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.execution.bounded_json import SerializationError, encode_bounded_json
from laptop.execution.execution_models import ExecutionAuthorization, ExecutionError

DEFAULT_NATIVE_BOOTSTRAP = "laptop.workers.system.operations:build_system_operation_registry"


@dataclass
class _ActiveNativeExec:
    proc: SpawnProcess
    done_event: threading.Event


def _load_bootstrap_registry(bootstrap_spec: str) -> OperationRegistry:
    """Resolve a server-configured module:factory into an OperationRegistry."""
    if ":" not in bootstrap_spec:
        raise OperationError(f"Invalid registry bootstrap spec: {bootstrap_spec!r}")
    mod_name, _, func_name = bootstrap_spec.partition(":")
    module = importlib.import_module(mod_name)
    factory = getattr(module, func_name)
    registry = factory()
    if not isinstance(registry, OperationRegistry):
        raise OperationError("Bootstrap factory did not return an OperationRegistry")
    return registry


def _native_child_worker(
    operation_id: str,
    parameters: dict[str, Any],
    max_output_bytes: int,
    bootstrap_spec: str,
    conn: Connection,
) -> None:
    """Controlled child-process entrypoint for trusted native diagnostics."""
    try:
        try:
            os.setsid()
        except OSError:
            pass

        registry = _load_bootstrap_registry(bootstrap_spec)
        _, validated, handler = registry.resolve_native_handler(operation_id, parameters)
        payload = handler(validated)
        encoded, _ = encode_bounded_json(payload, max_output_bytes)
        conn.send({"ok": True, "stdout": encoded})
    except SerializationError as exc:
        conn.send({"ok": False, "category": "serialization_error", "error": str(exc)})
    except OperationError as exc:
        conn.send({"ok": False, "category": "resolution_error", "error": str(exc)})
    except (OSError, ValueError, RuntimeError, TypeError) as exc:
        conn.send({"ok": False, "category": "execution_error", "error": str(exc)})
    finally:
        conn.close()


class NativeRunner:
    """Executes authorized native diagnostic handlers in isolated spawned processes."""

    def __init__(
        self,
        registry: OperationRegistry,
        max_concurrent: int = 4,
        registry_bootstrap: str = DEFAULT_NATIVE_BOOTSTRAP,
    ) -> None:
        if max_concurrent <= 0:
            raise ValueError("max_concurrent must be positive")
        self._registry = registry
        self._ctx = mp.get_context("spawn")
        self._semaphore = threading.BoundedSemaphore(max_concurrent)
        self._bootstrap = registry_bootstrap
        self._lock = threading.Lock()
        self._active: dict[str, _ActiveNativeExec] = {}
        self._cancelled: set[str] = set()

    def active_pids(self) -> dict[str, int | None]:
        with self._lock:
            return {eid: entry.proc.pid for eid, entry in self._active.items()}

    @staticmethod
    def _signal_process(proc: SpawnProcess, sig: signal.Signals) -> None:
        pid = proc.pid
        if pid is None:
            return
        try:
            # Only signal process group if child already called setsid() (pgid == pid).
            if os.getpgid(pid) == pid:
                os.killpg(pid, sig)
                return
        except (ProcessLookupError, OSError):
            pass
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass

    def _terminate_and_reap(self, proc: SpawnProcess, grace_seconds: float = 1.0) -> None:
        """Terminate process (sole owner), escalate to SIGKILL if needed, and confirm exit."""
        if not proc.is_alive():
            proc.join(timeout=0.1)
            return

        self._signal_process(proc, signal.SIGTERM)
        proc.join(timeout=grace_seconds)
        if proc.is_alive():
            self._signal_process(proc, signal.SIGKILL)
            proc.join(timeout=1.0)

        if proc.is_alive():
            raise ExecutionError(f"Failed to confirm termination of native process pid={proc.pid}")

    def cancel(self, execution_id: str) -> bool:
        """Signal an active native execution to terminate and wait for confirmed cleanup."""
        with self._lock:
            self._cancelled.add(execution_id)
            entry = self._active.get(execution_id)
        if entry is None:
            return False
        self._signal_process(entry.proc, signal.SIGTERM)
        if not entry.done_event.wait(timeout=2.0):
            self._signal_process(entry.proc, signal.SIGKILL)
            if not entry.done_event.wait(timeout=2.0):
                raise ExecutionError(
                    f"Timed out waiting for cancelled native process pid={entry.proc.pid}"
                )
        return True

    def cancel_task(self, task_id: str) -> int:
        """Cancel all active native executions belonging to task_id."""
        prefix = f"{task_id}:"
        with self._lock:
            matching = [
                (eid, entry) for eid, entry in self._active.items() if eid.startswith(prefix)
            ]
            for eid, _ in matching:
                self._cancelled.add(eid)
        for _, entry in matching:
            self._signal_process(entry.proc, signal.SIGTERM)
        for _, entry in matching:
            if not entry.done_event.wait(timeout=2.0):
                self._signal_process(entry.proc, signal.SIGKILL)
                if not entry.done_event.wait(timeout=2.0):
                    raise ExecutionError(
                        f"Timed out waiting for cancelled native process pid={entry.proc.pid}"
                    )
        return len(matching)

    def run(
        self,
        auth: ExecutionAuthorization,
        execution_id: str | None = None,
    ) -> tuple[ActionResult, str]:
        """Run an authorized native diagnostic in an isolated process.

        Returns (ActionResult, terminal_audit_event_type).
        """
        if not isinstance(auth, ExecutionAuthorization) or not auth.is_native:
            raise ExecutionError("Valid native ExecutionAuthorization is required")

        defn = self._registry.get(auth.operation_id)
        if defn.native_handler is None:
            raise ExecutionError(f"Operation '{auth.operation_id}' has no native handler")

        if auth.dry_run:
            return (
                ActionResult(
                    action_id=auth.action_id,
                    operation_name=auth.operation_id,
                    success=True,
                    dry_run=True,
                    exit_code=0,
                    stdout=f"[DRY-RUN] Would run native diagnostic: {auth.operation_id}",
                    duration_ms=0,
                ),
                "execution.completed",
            )

        if not self._semaphore.acquire(blocking=False):
            return (
                ActionResult(
                    action_id=auth.action_id,
                    operation_name=auth.operation_id,
                    success=False,
                    error="Native execution concurrency limit reached",
                    duration_ms=0,
                ),
                "execution.failed",
            )

        exec_id = execution_id or str(uuid.uuid4())
        timeout = min(auth.timeout_seconds, defn.timeout_seconds)
        max_bytes = min(auth.max_output_bytes, defn.max_output_bytes)
        start = time.monotonic()

        parent_conn, child_conn = self._ctx.Pipe(duplex=False)
        proc = self._ctx.Process(
            target=_native_child_worker,
            args=(auth.operation_id, auth.parameters, max_bytes, self._bootstrap, child_conn),
            daemon=False,
        )
        done_event = threading.Event()

        try:
            proc.start()
            child_conn.close()
            with self._lock:
                if exec_id in self._cancelled:
                    self._terminate_and_reap(proc)
                    return (
                        ActionResult(
                            action_id=auth.action_id,
                            operation_name=auth.operation_id,
                            success=False,
                            error="Execution cancelled",
                            duration_ms=int((time.monotonic() - start) * 1000),
                        ),
                        "execution.cancelled",
                    )
                self._active[exec_id] = _ActiveNativeExec(proc=proc, done_event=done_event)

            proc.join(timeout=timeout)
            duration_ms = int((time.monotonic() - start) * 1000)

            with self._lock:
                was_cancelled = exec_id in self._cancelled

            if was_cancelled:
                self._terminate_and_reap(proc)
                return (
                    ActionResult(
                        action_id=auth.action_id,
                        operation_name=auth.operation_id,
                        success=False,
                        exit_code=proc.exitcode,
                        error="Execution cancelled",
                        duration_ms=duration_ms,
                    ),
                    "execution.cancelled",
                )

            if proc.is_alive():
                self._terminate_and_reap(proc)
                return (
                    ActionResult(
                        action_id=auth.action_id,
                        operation_name=auth.operation_id,
                        success=False,
                        exit_code=proc.exitcode,
                        error=f"Native diagnostic timed out after {timeout}s",
                        duration_ms=duration_ms,
                    ),
                    "execution.timed_out",
                )

            if proc.exitcode != 0:
                return (
                    ActionResult(
                        action_id=auth.action_id,
                        operation_name=auth.operation_id,
                        success=False,
                        exit_code=proc.exitcode,
                        error=f"Native worker process crashed (exit code {proc.exitcode})",
                        duration_ms=duration_ms,
                    ),
                    "execution.failed",
                )

            if not parent_conn.poll(0.1):
                return (
                    ActionResult(
                        action_id=auth.action_id,
                        operation_name=auth.operation_id,
                        success=False,
                        exit_code=proc.exitcode,
                        error="Native worker process produced no output",
                        duration_ms=duration_ms,
                    ),
                    "execution.failed",
                )

            msg = parent_conn.recv()
            if msg.get("ok"):
                return (
                    ActionResult(
                        action_id=auth.action_id,
                        operation_name=auth.operation_id,
                        success=True,
                        exit_code=0,
                        stdout=str(msg["stdout"]),
                        duration_ms=duration_ms,
                    ),
                    "execution.completed",
                )

            return (
                ActionResult(
                    action_id=auth.action_id,
                    operation_name=auth.operation_id,
                    success=False,
                    exit_code=1,
                    error=f"{msg.get('category', 'execution_error')}: {msg.get('error', 'unknown')}",
                    duration_ms=duration_ms,
                ),
                "execution.failed",
            )
        finally:
            try:
                parent_conn.close()
            except OSError:
                pass
            try:
                if proc.is_alive():
                    self._terminate_and_reap(proc)
            finally:
                try:
                    proc.close()
                except ValueError:
                    pass
                with self._lock:
                    self._active.pop(exec_id, None)
                    self._cancelled.discard(exec_id)
                done_event.set()
                self._semaphore.release()
