"""Wi-Fi subsystem interface (planned for a future milestone)."""

from __future__ import annotations

from typing import Protocol

from laptop.core.models import DiagnosticFinding, TaskRecord


class WiFiInterface(Protocol):
    """Future Wi-Fi diagnostics and controlled repair interface (not yet implemented)."""

    def diagnose_wifi(self, task: TaskRecord) -> list[DiagnosticFinding]: ...
