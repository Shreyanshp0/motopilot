"""VPN subsystem interface (planned for a future milestone)."""

from __future__ import annotations

from typing import Protocol

from laptop.core.models import DiagnosticFinding, TaskRecord


class VPNInterface(Protocol):
    """Future VPN diagnostics and controlled repair interface (not yet implemented)."""

    def diagnose_vpn(self, task: TaskRecord) -> list[DiagnosticFinding]: ...
