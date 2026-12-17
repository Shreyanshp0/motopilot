"""Connectivity subsystem worker (Bluetooth active; Wi-Fi & VPN interfaces)."""

from __future__ import annotations

from typing import Any

from laptop.core.execution_service import ExecutionService
from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel
from laptop.workers.base import BaseWorker, WorkerError
from laptop.workers.connectivity.bluetooth.diagnostics import (
    classify_controller_status,
    classify_devices_list,
    classify_rfkill_status,
    classify_service_status,
)
from laptop.workers.connectivity.bluetooth.operations import BLUETOOTH_OPERATIONS
from laptop.workers.connectivity.bluetooth.repair import plan_bluetooth_repairs
from laptop.workers.connectivity.bluetooth.verification import verify_post_repair

BLUETOOTH_DIAGNOSTIC_INTENTS: tuple[str, ...] = (
    "diagnose_bluetooth",
    "check_bluetooth_status",
    "list_bluetooth_devices",
    "check_bluetooth_service",
)

BLUETOOTH_REPAIR_INTENTS: tuple[str, ...] = (
    "repair_bluetooth",
    "unblock_bluetooth_radio",
    "scan_bluetooth_devices",
    "start_bluetooth_service",
    "restart_bluetooth_service",
)

CONNECTIVITY_INTENTS: tuple[str, ...] = BLUETOOTH_DIAGNOSTIC_INTENTS + BLUETOOTH_REPAIR_INTENTS


class ConnectivityWorker(BaseWorker):
    """Subsystem worker for Bluetooth diagnostics/repair and future Wi-Fi/VPN."""

    name = "connectivity"
    description = "Connectivity diagnostics and controlled Bluetooth repair"

    def __init__(
        self,
        execution_service: ExecutionService,
        operation_registry: OperationRegistry,
    ) -> None:
        self._exec = execution_service
        self._op_registry = operation_registry

    @property
    def worker_id(self) -> str:
        return "connectivity"

    def required_binaries(self) -> tuple[str, ...]:
        return ("systemctl", "rfkill", "bluetoothctl")

    def declared_operations(self) -> tuple[str, ...]:
        return tuple(op.operation_id for op in BLUETOOTH_OPERATIONS)

    def required_permissions(self) -> tuple[PermissionLevel, ...]:
        return (
            PermissionLevel.READ_ONLY,
            PermissionLevel.SAFE_ALLOWLISTED,
            PermissionLevel.SYSTEM_MODIFICATION,
        )

    def supported_intents(self) -> tuple[str, ...]:
        return CONNECTIVITY_INTENTS

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if intent not in CONNECTIVITY_INTENTS:
            raise WorkerError(f"Unsupported connectivity intent: '{intent}'")
        if intent == "scan_bluetooth_devices":
            return self._op_registry.validate_parameters("bluetooth.devices.scan", parameters)
        if parameters:
            raise WorkerError(
                f"Intent '{intent}' does not accept parameters, got {sorted(parameters.keys())}"
            )
        return {}

    def _run_diag_op(self, task: TaskRecord, op_id: str, idx: int) -> ActionResult:
        defn, validated, argv = self._op_registry.build_command(op_id, {})
        action = ProposedAction(
            action_id=f"{task.task_id}:diag-{idx}",
            worker_name=self.worker_id,
            operation_name=defn.operation_id,
            description=defn.description,
            permission_level=PermissionLevel.READ_ONLY,
            argv=argv,
            parameters=validated,
        )
        return self._exec.execute(task_id=task.task_id, action=action)

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        intent = task.request.intent
        findings: list[DiagnosticFinding] = []

        if intent in (
            "diagnose_bluetooth",
            "repair_bluetooth",
            "check_bluetooth_service",
            "check_bluetooth_status",
            "start_bluetooth_service",
            "restart_bluetooth_service",
        ):
            findings.append(
                classify_service_status(self._run_diag_op(task, "bluetooth.service.status", 1))
            )

        if intent in (
            "diagnose_bluetooth",
            "repair_bluetooth",
            "check_bluetooth_status",
            "unblock_bluetooth_radio",
        ):
            findings.append(
                classify_rfkill_status(self._run_diag_op(task, "bluetooth.rfkill.list", 2))
            )

        if intent in ("diagnose_bluetooth", "repair_bluetooth", "check_bluetooth_status"):
            findings.append(
                classify_controller_status(
                    self._run_diag_op(task, "bluetooth.controller.show", 3)
                )
            )

        if intent in ("diagnose_bluetooth", "list_bluetooth_devices", "scan_bluetooth_devices"):
            findings.append(
                classify_devices_list(self._run_diag_op(task, "bluetooth.devices.list", 4))
            )

        return findings

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        return plan_bluetooth_repairs(
            task=task,
            findings=findings,
            registry=self._op_registry,
            worker_name=self.worker_id,
        )

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        return self._exec.execute(
            task_id="direct",
            action=action,
            dry_run_override=dry_run,
        )

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        return verify_post_repair(
            results=results,
            rerun_diagnostics=lambda: self.diagnose(task),
        )
