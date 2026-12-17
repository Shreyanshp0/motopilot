"""Process tracking and process-group termination for active executions."""

from __future__ import annotations

import os
import signal
import subprocess
import threading


class ProcessManager:
    """Thread-safe tracker for active subprocesses and their process groups."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._active: dict[str, subprocess.Popen[bytes]] = {}
        self._cancelled: set[str] = set()

    def register(self, execution_id: str, proc: subprocess.Popen[bytes]) -> None:
        with self._lock:
            self._active[execution_id] = proc

    def unregister(self, execution_id: str) -> None:
        with self._lock:
            self._active.pop(execution_id, None)
            self._cancelled.discard(execution_id)

    def is_cancelled(self, execution_id: str) -> bool:
        with self._lock:
            return execution_id in self._cancelled

    def active_pids(self) -> dict[str, int]:
        with self._lock:
            return {eid: proc.pid for eid, proc in self._active.items()}

    def terminate_group(self, proc: subprocess.Popen[bytes], grace_seconds: float = 1.0) -> None:
        """Terminate an entire process group (SIGTERM -> wait -> SIGKILL)."""
        if proc.poll() is not None:
            return
        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGTERM)
        except ProcessLookupError:
            return
        except OSError:
            proc.terminate()

        try:
            proc.wait(timeout=grace_seconds)
            return
        except subprocess.TimeoutExpired:
            pass

        try:
            pgid = os.getpgid(proc.pid)
            os.killpg(pgid, signal.SIGKILL)
        except ProcessLookupError:
            return
        except OSError:
            proc.kill()
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            pass

    def cancel(self, execution_id: str) -> bool:
        """Mark execution cancelled and terminate its process group if running."""
        with self._lock:
            self._cancelled.add(execution_id)
            proc = self._active.get(execution_id)
        if proc is None:
            return False
        self.terminate_group(proc)
        return True
