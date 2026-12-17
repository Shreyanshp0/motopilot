"""Read-only SystemWorker for CPU, memory, uptime, and OS diagnostics."""

from __future__ import annotations

import json
from typing import Any

from laptop.core.execution_service import ExecutionService
from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.core.operation_models import OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.security.permissions import PermissionLevel
from laptop.workers.base import BaseWorker, WorkerError
from laptop.workers.system.intents import (
    INTENT_CHECK_CPU_USAGE,
    INTENT_CHECK_MEMORY_USAGE,
    INTENT_CHECK_OS_INFO,
    INTENT_CHECK_SYSTEM_UPTIME,
    INTENT_GET_SYSTEM_INFO,
    SYSTEM_INTENTS,
)
from laptop.workers.system.operations import (
    OP_SYSTEM_CPU,
    OP_SYSTEM_MEMORY,
    OP_SYSTEM_OS_INFO,
    OP_SYSTEM_UPTIME,
    SYSTEM_OPERATIONS,
)


class SystemWorker(BaseWorker):
    """Read-only Linux system resource and OS information worker."""

    name = "system"
    description = "Read-only CPU, memory, swap, uptime, and OS diagnostics"

    def __init__(
        self,
        execution_service: ExecutionService,
        operation_registry: OperationRegistry,
    ) -> None:
        self._exec = execution_service
        self._op_registry = operation_registry

    @property
    def worker_id(self) -> str:
        return "system"

    def supported_intents(self) -> tuple[str, ...]:
        return SYSTEM_INTENTS

    def declared_operations(self) -> tuple[str, ...]:
        return tuple(op.operation_id for op in SYSTEM_OPERATIONS)

    def required_permissions(self) -> tuple[PermissionLevel, ...]:
        return (PermissionLevel.READ_ONLY,)

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if intent not in SYSTEM_INTENTS:
            raise WorkerError(f"Unsupported system intent: '{intent}'")
        if intent in (INTENT_CHECK_CPU_USAGE, INTENT_GET_SYSTEM_INFO):
            try:
                return self._op_registry.validate_parameters(OP_SYSTEM_CPU, parameters)
            except OperationError as exc:
                raise WorkerError(str(exc)) from exc
        if parameters:
            raise WorkerError(
                f"Intent '{intent}' does not accept parameters, got {sorted(parameters.keys())}"
            )
        return {}

    def _run_native_op(
        self,
        task: TaskRecord,
        op_id: str,
        params: dict[str, Any],
        idx: int,
    ) -> DiagnosticFinding:
        defn, validated, _ = self._op_registry.resolve_native_handler(op_id, params)
        action = ProposedAction(
            action_id=f"{task.task_id}:sys-{idx}",
            worker_name=self.worker_id,
            operation_name=defn.operation_id,
            description=defn.description,
            permission_level=PermissionLevel.READ_ONLY,
            argv=(),
            parameters=validated,
        )
        result = self._exec.execute(task_id=task.task_id, action=action)
        if not result.success:
            return DiagnosticFinding(
                component=op_id,
                status="error",
                summary=f"{op_id} failed: {result.error}",
                details={"error": result.error},
            )
        try:
            parsed = json.loads(result.stdout)
        except json.JSONDecodeError:
            details = {"raw": result.stdout}
        else:
            if isinstance(parsed, dict) and "data" in parsed and not parsed.get("truncated"):
                inner = parsed["data"]
                details = inner if isinstance(inner, dict) else {"value": inner}
            elif isinstance(parsed, dict):
                details = parsed
            else:
                details = {"value": parsed}
        return DiagnosticFinding(
            component=op_id,
            status="ok",
            summary=self._summarize(op_id, details),
            details=details,
        )

    @staticmethod
    def _summarize(op_id: str, details: dict[str, Any]) -> str:
        if op_id == OP_SYSTEM_CPU:
            return (
                f"CPU {details.get('utilization_percent')}% "
                f"({details.get('logical_cpus')} logical CPUs)"
            )
        if op_id == OP_SYSTEM_MEMORY:
            return f"RAM {details.get('usage_percent')}%, Swap {details.get('swap_usage_percent')}%"
        if op_id == OP_SYSTEM_UPTIME:
            return f"Uptime {details.get('human_readable')}"
        if op_id == OP_SYSTEM_OS_INFO:
            return f"{details.get('distro_name')} (kernel {details.get('kernel_release')})"
        return op_id

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        intent = task.request.intent
        cpu_params = (
            {"sample_interval_ms": task.request.parameters["sample_interval_ms"]}
            if "sample_interval_ms" in task.request.parameters
            else {}
        )

        plan: list[tuple[str, dict[str, Any]]] = []
        if intent in (INTENT_GET_SYSTEM_INFO, INTENT_CHECK_CPU_USAGE):
            plan.append((OP_SYSTEM_CPU, cpu_params))
        if intent in (INTENT_GET_SYSTEM_INFO, INTENT_CHECK_MEMORY_USAGE):
            plan.append((OP_SYSTEM_MEMORY, {}))
        if intent in (INTENT_GET_SYSTEM_INFO, INTENT_CHECK_SYSTEM_UPTIME):
            plan.append((OP_SYSTEM_UPTIME, {}))
        if intent in (INTENT_GET_SYSTEM_INFO, INTENT_CHECK_OS_INFO):
            plan.append((OP_SYSTEM_OS_INFO, {}))

        return [
            self._run_native_op(task, op_id, params, idx)
            for idx, (op_id, params) in enumerate(plan, start=1)
        ]

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        return []

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        return self._exec.execute(
            task_id="direct",
            action=action,
            dry_run_override=dry_run,
        )

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        ok_count = sum(1 for f in task.diagnostics if f.status == "ok")
        total = len(task.diagnostics)
        if total > 0 and ok_count == 0:
            return VerificationResult(
                verified=False,
                summary="All system resource diagnostics failed",
                checks=tuple(task.diagnostics),
            )
        return VerificationResult(
            verified=True,
            summary=f"System diagnostics completed ({ok_count}/{total} succeeded)",
            checks=tuple(task.diagnostics),
        )
