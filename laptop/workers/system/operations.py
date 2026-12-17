"""Immutable operation definitions for SystemWorker."""

from __future__ import annotations

from typing import Any

from laptop.core.operation_models import OperationDefinition, ParameterSpec
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel
from laptop.workers.system.resources import (
    collect_cpu_info,
    collect_memory_info,
    collect_os_info,
    collect_uptime_info,
)

OP_SYSTEM_CPU = "system.resources.cpu"
OP_SYSTEM_MEMORY = "system.resources.memory"
OP_SYSTEM_UPTIME = "system.resources.uptime"
OP_SYSTEM_OS_INFO = "system.resources.os_info"


def _collect_cpu(params: dict[str, Any]) -> dict[str, Any]:
    return collect_cpu_info(sample_interval_ms=int(params["sample_interval_ms"]))


def _collect_memory(_params: dict[str, Any]) -> dict[str, Any]:
    return collect_memory_info()


def _collect_uptime(_params: dict[str, Any]) -> dict[str, Any]:
    return collect_uptime_info()


def _collect_os(_params: dict[str, Any]) -> dict[str, Any]:
    return collect_os_info()


SYSTEM_OPERATIONS: tuple[OperationDefinition, ...] = (
    OperationDefinition(
        operation_id=OP_SYSTEM_CPU,
        worker="system",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=5,
        requires_approval=False,
        description="CPU hardware, load average, and bounded utilization diagnostics",
        parameter_specs=(
            ParameterSpec(
                name="sample_interval_ms",
                param_type=int,
                required=False,
                default=200,
                min_value=100,
                max_value=1000,
            ),
        ),
        native_handler=_collect_cpu,
    ),
    OperationDefinition(
        operation_id=OP_SYSTEM_MEMORY,
        worker="system",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=5,
        requires_approval=False,
        description="RAM and swap usage diagnostics",
        native_handler=_collect_memory,
    ),
    OperationDefinition(
        operation_id=OP_SYSTEM_UPTIME,
        worker="system",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=5,
        requires_approval=False,
        description="System uptime and boot time diagnostics",
        native_handler=_collect_uptime,
    ),
    OperationDefinition(
        operation_id=OP_SYSTEM_OS_INFO,
        worker="system",
        permission_level=PermissionLevel.READ_ONLY,
        timeout_seconds=5,
        requires_approval=False,
        description="Operating system and kernel diagnostics",
        native_handler=_collect_os,
    ),
)


def register_system_operations(registry: OperationRegistry) -> None:
    """Register all read-only SystemWorker operations in OperationRegistry."""
    for op in SYSTEM_OPERATIONS:
        registry.register(op)


def build_system_operation_registry() -> OperationRegistry:
    """Trusted child-process bootstrapper for SystemWorker native operations."""
    reg = OperationRegistry()
    register_system_operations(reg)
    reg.freeze()
    return reg
