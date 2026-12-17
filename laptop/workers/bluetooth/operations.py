"""Predefined read-only Bluetooth operations for OperationRegistry."""

from __future__ import annotations

from laptop.core.operation_models import OperationDefinition
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel

BLUETOOTH_OPERATIONS: tuple[OperationDefinition, ...] = (
    OperationDefinition(
        operation_id="bluetooth.service.status",
        worker="bluetooth",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Inspect bluetooth systemd service status",
        command_builder=lambda _p: ("systemctl", "status", "bluetooth", "--no-pager"),
    ),
    OperationDefinition(
        operation_id="bluetooth.rfkill.list",
        worker="bluetooth",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Check rfkill soft/hard block status for Bluetooth",
        command_builder=lambda _p: ("rfkill", "list", "bluetooth"),
    ),
    OperationDefinition(
        operation_id="bluetooth.controller.show",
        worker="bluetooth",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="Inspect default Bluetooth controller state",
        command_builder=lambda _p: ("bluetoothctl", "show"),
    ),
    OperationDefinition(
        operation_id="bluetooth.devices.list",
        worker="bluetooth",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=10,
        requires_approval=False,
        description="List known Bluetooth devices",
        command_builder=lambda _p: ("bluetoothctl", "devices"),
    ),
)


def register_bluetooth_operations(registry: OperationRegistry) -> None:
    """Register all read-only Bluetooth diagnostic operations."""
    for op in BLUETOOTH_OPERATIONS:
        registry.register(op)
