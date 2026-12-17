"""Policy engine enforcing permission levels, allowlists, prohibitions, and execution authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from laptop.core.config import PermissionsConfig
from laptop.core.models import ProposedAction
from laptop.core.operation_models import OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.security.permissions import ApprovalError, ApprovalToken, PermissionLevel
from laptop.security.privilege import PrivilegePolicy


class AuthorizationError(PermissionError):
    """Raised when an operation is not authorized for execution."""


class ApprovalValidator(Protocol):
    """Minimal protocol satisfied by both ApprovalStore and ApprovalRepository."""

    def validate_and_consume(
        self,
        token_id: str,
        task_id: str,
        action_id: str,
        operation_hash: str,
    ) -> ApprovalToken: ...


@dataclass(frozen=True)
class PolicyDecision:
    """Result of evaluating a ProposedAction against security policy."""

    allowed: bool
    requires_approval: bool
    dry_run: bool
    reason: str


class PolicyEngine:
    """Evaluates proposed worker actions against PermissionsConfig (fail-closed)."""

    def __init__(
        self,
        config: PermissionsConfig,
        privilege_policy: PrivilegePolicy | None = None,
    ) -> None:
        self._config = config
        self._allowlist = frozenset(config.level_1_allowlist)
        self._prohibited = frozenset(config.prohibited_operations)
        self._privilege = privilege_policy or PrivilegePolicy(polkit_enabled=False)

    def evaluate(
        self, action: ProposedAction, dry_run_override: bool | None = None
    ) -> PolicyDecision:
        """Determine whether an action is allowed, requires approval, or is prohibited."""
        dry_run = (
            dry_run_override if dry_run_override is not None else self._config.execution.dry_run
        )

        if action.operation_name in self._prohibited:
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                dry_run=dry_run,
                reason=f"Operation '{action.operation_name}' is unconditionally prohibited",
            )

        priv_ok, priv_reason = self._privilege.check_allowed(action.operation_name)
        if not priv_ok:
            return PolicyDecision(
                allowed=False,
                requires_approval=False,
                dry_run=dry_run,
                reason=priv_reason,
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

        return PolicyDecision(
            allowed=False,
            requires_approval=False,
            dry_run=dry_run,
            reason=f"Unknown permission level: {level!r}",
        )

    def authorize_execution(
        self,
        action: ProposedAction,
        task_id: str,
        operation_registry: OperationRegistry,
        approval_validator: ApprovalValidator | None = None,
        approval_token_id: str | None = None,
        dry_run_override: bool | None = None,
    ) -> ExecutionAuthorization:
        """Validate registry, policy, and approval to produce an ExecutionAuthorization.

        Dry-run never bypasses authorization or approval requirements.
        """
        try:
            defn = operation_registry.get(action.operation_name)
            if defn.native_handler is not None:
                validated_params = operation_registry.validate_parameters(
                    action.operation_name, action.parameters
                )
                trusted_argv: tuple[str, ...] = ()
            else:
                defn, validated_params, trusted_argv = operation_registry.build_command(
                    action.operation_name, action.parameters
                )
        except OperationError as exc:
            raise AuthorizationError(f"Operation registry validation failed: {exc}") from exc

        if defn.worker != action.worker_name:
            raise AuthorizationError("Action worker_name does not match registered operation")
        if defn.permission_level != action.permission_level:
            raise AuthorizationError("Action permission_level does not match registered operation")
        if trusted_argv != action.argv:
            raise AuthorizationError("Action argv does not match trusted command builder output")

        decision = self.evaluate(action, dry_run_override=dry_run_override)
        if not decision.allowed:
            raise AuthorizationError(decision.reason)

        if decision.requires_approval or defn.requires_approval:
            if approval_validator is None or not approval_token_id:
                raise AuthorizationError(
                    f"Operation '{action.operation_name}' requires an approved token"
                )
            try:
                approval_validator.validate_and_consume(
                    token_id=approval_token_id,
                    task_id=task_id,
                    action_id=action.action_id,
                    operation_hash=action.operation_hash,
                )
            except ApprovalError as exc:
                raise AuthorizationError(f"Approval validation failed: {exc}") from exc

        return ExecutionAuthorization(
            task_id=task_id,
            action_id=action.action_id,
            operation_id=defn.operation_id,
            operation_hash=action.operation_hash,
            argv=trusted_argv,
            timeout_seconds=min(
                defn.timeout_seconds, self._config.execution.default_timeout_seconds
            ),
            max_output_bytes=min(defn.max_output_bytes, self._config.execution.max_output_bytes),
            dry_run=decision.dry_run,
            approval_token_id=approval_token_id,
            is_native=(defn.native_handler is not None),
            parameters=validated_params,
        )
