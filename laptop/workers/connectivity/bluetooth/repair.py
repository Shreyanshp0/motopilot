"""Controlled Bluetooth repair planning based on intent and diagnostic findings."""

from __future__ import annotations

from typing import Any

from laptop.core.models import DiagnosticFinding, ProposedAction, TaskRecord
from laptop.core.operation_registry import OperationRegistry


def _build_proposed(
    registry: OperationRegistry,
    worker_name: str,
    task_id: str,
    op_id: str,
    idx: int,
    params: dict[str, Any],
) -> ProposedAction:
    defn, validated, argv = registry.build_command(op_id, params)
    return ProposedAction(
        action_id=f"{task_id}:repair-{idx}",
        worker_name=worker_name,
        operation_name=defn.operation_id,
        description=defn.description,
        permission_level=defn.permission_level,
        argv=argv,
        parameters=validated,
    )


def plan_bluetooth_repairs(
    task: TaskRecord,
    findings: list[DiagnosticFinding],
    registry: OperationRegistry,
    worker_name: str = "connectivity",
) -> list[ProposedAction]:
    """Propose predefined Bluetooth repair actions for the task's intent and findings."""
    intent = task.request.intent
    params = task.request.parameters

    direct_map = {
        "unblock_bluetooth_radio": "bluetooth.radio.unblock",
        "scan_bluetooth_devices": "bluetooth.devices.scan",
        "start_bluetooth_service": "bluetooth.service.start",
        "restart_bluetooth_service": "bluetooth.service.restart",
    }
    if intent in direct_map:
        return [
            _build_proposed(
                registry, worker_name, task.task_id, direct_map[intent], 1, params
            )
        ]

    if intent != "repair_bluetooth":
        return []

    classifications = {
        f.component: f.details.get("classification") for f in findings
    }
    actions: list[ProposedAction] = []
    idx = 1

    if classifications.get("bluetooth.rfkill") == "radio_blocked":
        actions.append(
            _build_proposed(registry, worker_name, task.task_id, "bluetooth.radio.unblock", idx, {})
        )
        idx += 1

    svc_state = classifications.get("bluetooth.service")
    if svc_state == "service_stopped":
        actions.append(
            _build_proposed(registry, worker_name, task.task_id, "bluetooth.service.start", idx, {})
        )
    elif svc_state == "daemon_failure":
        actions.append(
            _build_proposed(
                registry, worker_name, task.task_id, "bluetooth.service.restart", idx, {}
            )
        )

    return actions
