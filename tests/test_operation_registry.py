"""Unit tests for Phase A: Operation Registry."""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

from laptop.core.operation_models import (
    OperationDefinition,
    OperationError,
    ParameterSpec,
)
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel


class TestOperationRegistry(unittest.TestCase):
    def _sample_op(self, op_id: str = "bluetooth.service.status") -> OperationDefinition:
        return OperationDefinition(
            operation_id=op_id,
            worker="bluetooth",
            permission_level=PermissionLevel.READ_ONLY,
            timeout_seconds=10,
            requires_approval=False,
            description="Check bluetooth systemd service status",
            parameter_specs=(
                ParameterSpec(
                    name="lines",
                    param_type=int,
                    required=False,
                    default=20,
                ),
            ),
            command_builder=lambda params: (
                "systemctl",
                "status",
                "bluetooth",
                f"--lines={params['lines']}",
            ),
        )

    def test_register_and_build_command(self) -> None:
        reg = OperationRegistry()
        reg.register(self._sample_op())
        defn, validated, argv = reg.build_command("bluetooth.service.status", {"lines": 10})
        self.assertEqual(defn.worker, "bluetooth")
        self.assertEqual(validated["lines"], 10)
        self.assertEqual(argv, ("systemctl", "status", "bluetooth", "--lines=10"))

    def test_duplicate_operation_rejected(self) -> None:
        reg = OperationRegistry()
        reg.register(self._sample_op())
        with self.assertRaises(OperationError):
            reg.register(self._sample_op())

    def test_unknown_operation_rejected(self) -> None:
        reg = OperationRegistry()
        with self.assertRaises(OperationError):
            reg.build_command("does.not.exist", {})

    def test_invalid_parameters_rejected(self) -> None:
        reg = OperationRegistry()
        reg.register(self._sample_op())
        with self.assertRaises(OperationError):
            reg.build_command("bluetooth.service.status", {"unknown": 1})
        with self.assertRaises(OperationError):
            reg.build_command("bluetooth.service.status", {"lines": True})
        with self.assertRaises(OperationError):
            reg.build_command("bluetooth.service.status", {"lines": "twenty"})

    def test_immutable_after_registration_and_freeze(self) -> None:
        reg = OperationRegistry()
        op = self._sample_op()
        reg.register(op)
        reg.freeze()
        with self.assertRaises(FrozenInstanceError):
            op.timeout_seconds = 999  # type: ignore[misc]
        with self.assertRaises(OperationError):
            reg.register(self._sample_op("bluetooth.other"))


if __name__ == "__main__":
    unittest.main()
