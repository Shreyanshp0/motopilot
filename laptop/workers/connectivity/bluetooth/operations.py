"""Predefined Bluetooth diagnostic and controlled repair operations."""

from __future__ import annotations

from laptop.core.operation_models import OperationDefinition, ParameterSpec
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel

BLUETOOTH_DIAGNOSTIC_OPERATIONS: tuple[OperationDefinition, ...] = (
    OperationDefinition(
        operation_id="bluetooth.service.status",
        worker="connectivity",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Inspect bluetooth systemd service status",
        command_builder=lambda _p: ("systemctl", "status", "bluetooth", "--no-pager"),
    ),
    OperationDefinition(
        operation_id="bluetooth.rfkill.list",
        worker="connectivity",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Check rfkill soft/hard block status for Bluetooth",
        command_builder=lambda _p: ("rfkill", "list", "bluetooth"),
    ),
    OperationDefinition(
        operation_id="bluetooth.controller.show",
        worker="connectivity",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Inspect default Bluetooth controller state",
        command_builder=lambda _p: ("bluetoothctl", "show"),
    ),
    OperationDefinition(
        operation_id="bluetooth.devices.list",
        worker="connectivity",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="List known Bluetooth devices",
        command_builder=lambda _p: ("bluetoothctl", "devices"),
    ),
)

BLUETOOTH_REPAIR_OPERATIONS: tuple[OperationDefinition, ...] = (
    OperationDefinition(
        operation_id="bluetooth.radio.unblock",
        worker="connectivity",
        permission_level=PermissionLevel.SYSTEM_MODIFICATION,
        timeout_seconds=10,
        requires_approval=True,
        description="Unblock Bluetooth radio via rfkill",
        command_builder=lambda _p: ("rfkill", "unblock", "bluetooth"),
    ),
    OperationDefinition(
        operation_id="bluetooth.devices.scan",
        worker="connectivity",
        permission_level=PermissionLevel.SAFE_ALLOWLISTED,
        timeout_seconds=15,
        requires_approval=True,
        description="Trigger bounded Bluetooth device discovery scan",
        parameter_specs=(
            ParameterSpec(
                name="timeout_sec",
                param_type=int,
                required=False,
                default=5,
                allowed_values=(3, 5, 10),
            ),
        ),
        command_builder=lambda p: (
            "bluetoothctl",
            "--timeout",
            str(p["timeout_sec"]),
            "scan",
            "on",
        ),
    ),
    OperationDefinition(
        operation_id="bluetooth.service.start",
        worker="connectivity",
        permission_level=PermissionLevel.SYSTEM_MODIFICATION,
        timeout_seconds=15,
        requires_approval=True,
        description="Start bluetooth systemd service via pkexec",
        command_builder=lambda _p: ("pkexec", "systemctl", "start", "bluetooth"),
    ),
    OperationDefinition(
        operation_id="bluetooth.service.restart",
        worker="connectivity",
        permission_level=PermissionLevel.SYSTEM_MODIFICATION,
        timeout_seconds=15,
        requires_approval=True,
        description="Restart bluetooth systemd service via pkexec",
        command_builder=lambda _p: ("pkexec", "systemctl", "restart", "bluetooth"),
    ),
)

BLUETOOTH_OPERATIONS: tuple[OperationDefinition, ...] = (
    BLUETOOTH_DIAGNOSTIC_OPERATIONS + BLUETOOTH_REPAIR_OPERATIONS
)


def register_bluetooth_operations(registry: OperationRegistry) -> None:
    """Register all Bluetooth diagnostic and controlled repair operations."""
    for op in BLUETOOTH_OPERATIONS:
        registry.register(op)
