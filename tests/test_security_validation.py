"""Security validation tests for Phase 5."""

from __future__ import annotations

import sys
import unittest

from laptop.core.config import PermissionsConfig
from laptop.core.models import ProposedAction
from laptop.core.operation_models import OperationDefinition, OperationError, ParameterSpec
from laptop.core.operation_registry import OperationRegistry
from laptop.core.policy_engine import AuthorizationError, PolicyEngine
from laptop.execution.command_runner import CommandRunner
from laptop.execution.execution_models import ExecutionAuthorization
from laptop.security.permissions import ApprovalStore, PermissionLevel


class TestSecurityValidation(unittest.TestCase):
    def _registry(self) -> OperationRegistry:
        reg = OperationRegistry()
        reg.register(
            OperationDefinition(
                operation_id="safe.echo",
                worker="system",
                permission_level=PermissionLevel.READ_ONLY,
                timeout_seconds=5,
                requires_approval=False,
                description="Echo safe alphanumeric name",
                parameter_specs=(
                    ParameterSpec(
                        name="target",
                        param_type=str,
                        required=True,
                        pattern=r"[A-Za-z0-9_.-]+",
                    ),
                ),
                command_builder=lambda p: (
                    sys.executable,
                    "-c",
                    "import sys; print(sys.argv[1])",
                    p["target"],
                ),
            )
        )
        reg.freeze()
        return reg

    def test_shell_metacharacters_and_nul_rejected_in_params(self) -> None:
        reg = self._registry()
        for bad in ("; rm -rf /", "$(whoami)", "`id`", "foo | cat /etc/passwd", "a\x00b"):
            with self.assertRaises(OperationError):
                reg.build_command("safe.echo", {"target": bad})

    def test_arbitrary_executable_or_tampered_argv_rejected_by_policy(self) -> None:
        reg = self._registry()
        engine = PolicyEngine(PermissionsConfig())
        tampered = ProposedAction(
            action_id="a1",
            worker_name="system",
            operation_name="safe.echo",
            description="Tampered argv",
            permission_level=PermissionLevel.READ_ONLY,
            argv=("/bin/sh", "-c", "id"),
            parameters={"target": "ok"},
        )
        with self.assertRaises(AuthorizationError):
            engine.authorize_execution(tampered, task_id="t1", operation_registry=reg)

    def test_task_and_action_mismatch_rejected(self) -> None:
        reg = OperationRegistry()
        reg.register(
            OperationDefinition(
                operation_id="sys.mod",
                worker="system",
                permission_level=PermissionLevel.SYSTEM_MODIFICATION,
                timeout_seconds=5,
                requires_approval=True,
                description="Modify",
                command_builder=lambda _p: (sys.executable, "-c", "print('ok')"),
            )
        )
        reg.freeze()
        engine = PolicyEngine(PermissionsConfig())
        store = ApprovalStore(default_ttl_seconds=60)
        action = ProposedAction(
            action_id="act-A",
            worker_name="system",
            operation_name="sys.mod",
            description="Modify",
            permission_level=PermissionLevel.SYSTEM_MODIFICATION,
            argv=(sys.executable, "-c", "print('ok')"),
        )
        tok = store.issue_token("task-1", "act-A", action.operation_hash)
        store.record_decision(tok.token_id, approved=True)

        # Wrong task_id
        with self.assertRaises(AuthorizationError):
            engine.authorize_execution(
                action,
                task_id="task-2",
                operation_registry=reg,
                approval_validator=store,
                approval_token_id=tok.token_id,
            )

        # Wrong action_id
        wrong_action = ProposedAction(
            action_id="act-B",
            worker_name="system",
            operation_name="sys.mod",
            description="Modify",
            permission_level=PermissionLevel.SYSTEM_MODIFICATION,
            argv=(sys.executable, "-c", "print('ok')"),
        )
        with self.assertRaises(AuthorizationError):
            engine.authorize_execution(
                wrong_action,
                task_id="task-1",
                operation_registry=reg,
                approval_validator=store,
                approval_token_id=tok.token_id,
            )

    def test_unregistered_executable_rejected_by_runner(self) -> None:
        reg = self._registry()
        runner = CommandRunner(reg)
        auth = ExecutionAuthorization(
            task_id="t1",
            action_id="a1",
            operation_id="arbitrary.exec",
            operation_hash="h1",
            argv=("/bin/sh", "-c", "echo pwn"),
            timeout_seconds=5,
            max_output_bytes=1024,
        )
        with self.assertRaises(OperationError):
            runner.run(auth)


if __name__ == "__main__":
    unittest.main()
