"""Narrow privilege boundary for operations requiring Polkit elevation."""

from __future__ import annotations

from dataclasses import dataclass

PRIVILEGED_OPERATIONS: frozenset[str] = frozenset(
    {
        "bluetooth.service.restart",
        "bluetooth.service.start",
    }
)


@dataclass(frozen=True)
class PrivilegePolicy:
    """Controls whether allowlisted Polkit-elevated operations are enabled.

    By default `polkit_enabled=False` so privileged operations remain blocked
    until a Fedora Polkit policy is explicitly installed and verified.
    """

    polkit_enabled: bool = False
    allowlisted_operations: frozenset[str] = PRIVILEGED_OPERATIONS

    def is_privileged(self, operation_id: str) -> bool:
        return operation_id in self.allowlisted_operations

    def check_allowed(self, operation_id: str) -> tuple[bool, str]:
        if not self.is_privileged(operation_id):
            return True, "Unprivileged operation"
        if not self.polkit_enabled:
            return (
                False,
                (
                    f"Privileged operation '{operation_id}' is disabled: "
                    "Polkit policy is not installed/verified"
                ),
            )
        return True, f"Privileged operation '{operation_id}' permitted via Polkit allowlist"
