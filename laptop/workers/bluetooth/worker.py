"""Read-only Bluetooth diagnostic worker using ExecutionService."""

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
from laptop.workers.bluetooth.diagnostics import (
    classify_controller_status,
    classify_devices_list,
    classify_rfkill_status,
    classify_service_status,
)
from laptop.workers.bluetooth.verification import verify_bluetooth_diagnostics

SUPPORTED_BLUETOOTH_INTENTS: tuple[str, ...] = (
    "diagnose_bluetooth",
    "check_bluetooth_status",
    "list_bluetooth_devices",
    "check_bluetooth_service",
)


class BluetoothWorker(BaseWorker):
    """Read-only Bluetooth diagnostics worker."""

    name = "bluetooth"
    description = "Read-only Bluetooth service, rfkill, controller, and device diagnostics"

    def __init__(
        self,
        execution_service: ExecutionService,
        operation_registry: OperationRegistry,
    ) -> None:
        self._exec = execution_service
        self._op_registry = operation_registry

    def supported_intents(self) -> tuple[str, ...]:
        return SUPPORTED_BLUETOOTH_INTENTS

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if intent not in SUPPORTED_BLUETOOTH_INTENTS:
            raise WorkerError(f"Unsupported Bluetooth intent: '{intent}'")
        if parameters:
            raise WorkerError(
                f"Intent '{intent}' does not accept parameters, got {sorted(parameters.keys())}"
            )
        return {}

    def _run_diagnostic_op(self, task: TaskRecord, op_id: str, idx: int) -> ActionResult:
        defn, validated, argv = self._op_registry.build_command(op_id, {})
        action = ProposedAction(
            action_id=f"{task.task_id}:diag-{idx}",
            worker_name=self.name,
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

        if intent in ("diagnose_bluetooth", "check_bluetooth_service", "check_bluetooth_status"):
            res = self._run_diagnostic_op(task, "bluetooth.service.status", 1)
            findings.append(classify_service_status(res))

        if intent in ("diagnose_bluetooth", "check_bluetooth_status"):
            res_rf = self._run_diagnostic_op(task, "bluetooth.rfkill.list", 2)
            findings.append(classify_rfkill_status(res_rf))
            res_ctl = self._run_diagnostic_op(task, "bluetooth.controller.show", 3)
            findings.append(classify_controller_status(res_ctl))

        if intent in ("diagnose_bluetooth", "list_bluetooth_devices"):
            res_dev = self._run_diagnostic_op(task, "bluetooth.devices.list", 4)
            findings.append(classify_devices_list(res_dev))

        return findings

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        # Initial release supports read-only diagnostics only.
        return []

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        return self._exec.execute(
            task_id="direct",
            action=action,
            dry_run_override=dry_run,
        )

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        return verify_bluetooth_diagnostics(task.diagnostics, results)
