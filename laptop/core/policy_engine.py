"""Policy engine enforcing permission levels, allowlists, prohibitions, and dry-run mode."""

from __future__ import annotations

from dataclasses import dataclass

from laptop.core.config import PermissionsConfig
from laptop.core.models import ProposedAction
from laptop.security.permissions import PermissionLevel


@dataclass(frozen=True)
class PolicyDecision:
    """Result of evaluating a ProposedAction against security policy."""

    allowed: bool
    requires_approval: bool
    dry_run: bool
    reason: str


class PolicyEngine:
    """Evaluates proposed worker actions against PermissionsConfig (fail-closed)."""

    def __init__(self, config: PermissionsConfig) -> None:
        self._config = config
        self._allowlist = frozenset(config.level_1_allowlist)
        self._prohibited = frozenset(config.prohibited_operations)

    def evaluate(self, action: ProposedAction, dry_run_override: bool | None = None) -> PolicyDecision:
        """Determine whether an action is allowed, requires approval, or is prohibited."""
        dry_run = (
            dry_run_override
            if dry_run_override is not None
            else self._config.execution.dry_run
        )

        if action.operation_name in self._prohibited:
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                dry_run=dry_run,
                reason=f"Operation '{action.operation_name}' is unconditionally prohibited",
            )

        level = action.permission_level

        if level == PermissionLevel.READ_ONLY:
            return PolicyDecision(
                allowed=True,
                requires_approval=False,
                dry_run=dry_run,
                reason="Level 0 (read-only) operation permitted automatically",
            )

        if level == PermissionLevel.SAFE_ALLOWLISTED:
            if action.operation_name in self._allowlist:
                return PolicyDecision(
                    allowed=True,
                    requires_approval=False,
                    dry_run=dry_run,
                    reason=f"Level 1 operation '{action.operation_name}' is explicitly allowlisted",
                )
            return PolicyDecision(
                allowed=True,
                requires_approval=True,
                dry_run=dry_run,
                reason=(
                    f"Level 1 operation '{action.operation_name}' is not allowlisted; "
                    "explicit approval required"
                ),
            )

        if level in (PermissionLevel.SYSTEM_MODIFICATION, PermissionLevel.HIGH_RISK):
            return PolicyDecision(
                allowed=True,
                requires_approval=True,
                dry_run=dry_run,
                reason=f"Level {int(level)} operation requires explicit user approval",
            )

        # Fail closed on unknown permission levels.
        return PolicyDecision(
            allowed=False,
            requires_approval=False,
            dry_run=dry_run,
            reason=f"Unknown permission level: {level!r}",
        )
