"""Unit tests for permission enforcement, policy engine, and approval tokens."""

from __future__ import annotations

import unittest
from datetime import datetime, timedelta, timezone

from laptop.core.config import PermissionsConfig
from laptop.core.models import ProposedAction
from laptop.core.operation_models import OperationDefinition
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import AuthorizationError, PolicyEngine
from laptop.security.permissions import (
    ApprovalError,
    ApprovalStatus,
    ApprovalStore,
    PermissionLevel,
)


class TestPolicyAndApprovals(unittest.TestCase):
    def _make_action(
        self,
        operation_name: str = "bluetooth_status",
        level: PermissionLevel = PermissionLevel.READ_ONLY,
        argv: tuple[str, ...] = ("bluetoothctl", "show"),
    ) -> ProposedAction:
        return ProposedAction(
            action_id="act-1",
            worker_name="bluetooth",
            operation_name=operation_name,
            description="Test action",
            permission_level=level,
            argv=argv,
        )

    def test_level_0_auto_allowed(self) -> None:
        engine = PolicyEngine(PermissionsConfig())
        decision = engine.evaluate(self._make_action(level=PermissionLevel.READ_ONLY))
        self.assertTrue(decision.allowed)
        self.assertFalse(decision.requires_approval)

    def test_level_1_requires_allowlist(self) -> None:
        action = self._make_action("start_dev_server", PermissionLevel.SAFE_ALLOWLISTED)

        engine_default = PolicyEngine(PermissionsConfig(level_1_allowlist=()))
        dec1 = engine_default.evaluate(action)
        self.assertTrue(dec1.allowed)
        self.assertTrue(dec1.requires_approval)

        engine_allow = PolicyEngine(
            PermissionsConfig(level_1_allowlist=("start_dev_server",))
        )
        dec2 = engine_allow.evaluate(action)
        self.assertTrue(dec2.allowed)
        self.assertFalse(dec2.requires_approval)

    def test_level_2_and_3_require_approval(self) -> None:
        engine = PolicyEngine(PermissionsConfig())
        for lvl in (PermissionLevel.SYSTEM_MODIFICATION, PermissionLevel.HIGH_RISK):
            decision = engine.evaluate(self._make_action("restart_bt", lvl))
            self.assertTrue(decision.allowed)
            self.assertTrue(decision.requires_approval)

    def test_prohibited_operation_blocked(self) -> None:
        engine = PolicyEngine(PermissionsConfig())
        decision = engine.evaluate(
            self._make_action("arbitrary_shell", PermissionLevel.READ_ONLY)
        )
        self.assertFalse(decision.allowed)

    def test_dry_run_override(self) -> None:
        engine = PolicyEngine(PermissionsConfig())
        decision = engine.evaluate(
            self._make_action(level=PermissionLevel.READ_ONLY),
            dry_run_override=True,
        )
        self.assertTrue(decision.dry_run)

    def test_approval_token_lifecycle_and_replay_prevention(self) -> None:
        t0 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
        store = ApprovalStore(default_ttl_seconds=60)
        action = self._make_action("restart_bluetooth", PermissionLevel.SYSTEM_MODIFICATION)

        token = store.issue_token(
            task_id="task-1",
            action_id=action.action_id,
            operation_hash=action.operation_hash,
            now=t0,
        )
        self.assertEqual(token.status, ApprovalStatus.PENDING)

        store.record_decision(token.token_id, approved=True, now=t0 + timedelta(seconds=5))
        consumed = store.validate_and_consume(
            token.token_id,
            task_id="task-1",
            action_id=action.action_id,
            operation_hash=action.operation_hash,
            now=t0 + timedelta(seconds=10),
        )
        self.assertTrue(consumed.consumed)

        # Replay must fail
        with self.assertRaises(ApprovalError):
            store.validate_and_consume(
                token.token_id,
                task_id="task-1",
                action_id=action.action_id,
                operation_hash=action.operation_hash,
                now=t0 + timedelta(seconds=11),
            )

    def test_approval_token_expiration_and_mismatch(self) -> None:
        t0 = datetime(2026, 12, 17, 12, 0, 0, tzinfo=timezone.utc)
        store = ApprovalStore(default_ttl_seconds=30)
        action = self._make_action("restart_bluetooth", PermissionLevel.SYSTEM_MODIFICATION)
        other_action = self._make_action(
            "restart_network",
            PermissionLevel.SYSTEM_MODIFICATION,
            argv=("systemctl", "restart", "NetworkManager"),
        )

        token = store.issue_token("task-1", action.action_id, action.operation_hash, now=t0)
        store.record_decision(token.token_id, approved=True, now=t0 + timedelta(seconds=1))

        # Different operation hash must fail
        with self.assertRaises(ApprovalError):
            store.validate_and_consume(
                token.token_id,
                task_id="task-1",
                action_id=action.action_id,
                operation_hash=other_action.operation_hash,
                now=t0 + timedelta(seconds=2),
            )

        # Expired token must fail
        with self.assertRaises(ApprovalError):
            store.validate_and_consume(
                token.token_id,
                task_id="task-1",
                action_id=action.action_id,
                operation_hash=action.operation_hash,
                now=t0 + timedelta(seconds=31),
            )

    def test_authorize_execution_and_dry_run_never_bypasses_auth(self) -> None:
        reg = OperationRegistry()
        reg.register(
            OperationDefinition(
                operation_id="bt.restart",
                worker="bluetooth",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                timeout_seconds=10,
                requires_approval=True,
                description="Restart bluetooth",
                command_builder=lambda p: ("systemctl", "restart", "bluetooth"),
            )
        )
        engine = PolicyEngine(PermissionsConfig())
        action = ProposedAction(
            action_id="act-1",
            worker_name="bluetooth",
            operation_name="bt.restart",
            description="Restart bluetooth",
            permission_level=PermissionLevel.SYSTEM_MODIFICATION,
            argv=("systemctl", "restart", "bluetooth"),
        )
        store = ApprovalStore(default_ttl_seconds=60)

        # Dry-run without approval must still be rejected
        with self.assertRaises(AuthorizationError):
            engine.authorize_execution(
                action,
                task_id="task-1",
                operation_registry=reg,
                approval_validator=store,
                approval_token_id=None,
                dry_run_override=True,
            )

        # With valid approved token, dry-run succeeds and consumes token
        tok = store.issue_token("task-1", action.action_id, action.operation_hash)
        store.record_decision(tok.token_id, approved=True)
        auth = engine.authorize_execution(
            action,
            task_id="task-1",
            operation_registry=reg,
            approval_validator=store,
            approval_token_id=tok.token_id,
            dry_run_override=True,
        )
        self.assertTrue(auth.dry_run)
        self.assertEqual(auth.operation_id, "bt.restart")


if __name__ == "__main__":
    unittest.main()
