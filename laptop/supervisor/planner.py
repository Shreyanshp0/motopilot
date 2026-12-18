"""Replaceable planner interface and deterministic M3.1 planner."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any
from uuid import uuid4

from laptop.core.objective_models import ObjectiveRecord
from laptop.supervisor.exceptions import PlanningError
from laptop.supervisor.models import ExecutionPlan, PlanStep
from laptop.workers.base import WorkerCapability

# Exact unambiguous phrase -> ordered list of (intent, title, description)
_DETERMINISTIC_RULES: list[tuple[tuple[str, ...], list[tuple[str, str, str]]]] = [
    (
        ("diagnose and fix bluetooth", "fix bluetooth", "repair bluetooth"),
        [
            (
                "diagnose_bluetooth",
                "Diagnose Bluetooth state",
                "Run read-only Bluetooth service, rfkill, controller, and device checks",
            ),
            (
                "repair_bluetooth",
                "Propose and apply Bluetooth repair",
                "Plan and apply authorized Bluetooth recovery based on diagnostics",
            ),
        ],
    ),
    (
        ("diagnose bluetooth", "check bluetooth"),
        [
            (
                "diagnose_bluetooth",
                "Diagnose Bluetooth state",
                "Run read-only Bluetooth diagnostics",
            ),
        ],
    ),
    (
        ("list bluetooth devices",),
        [
            (
                "list_bluetooth_devices",
                "List Bluetooth devices",
                "List known and paired Bluetooth devices",
            ),
        ],
    ),
    (
        ("check bluetooth service",),
        [
            (
                "check_bluetooth_service",
                "Check Bluetooth service",
                "Inspect bluetooth systemd service status",
            ),
        ],
    ),
    (
        ("system info", "system status", "check system"),
        [
            (
                "get_system_info",
                "Collect system resource info",
                "Collect CPU, memory, uptime, and OS diagnostics",
            ),
        ],
    ),
    (
        ("cpu usage", "check cpu"),
        [
            (
                "check_cpu_usage",
                "Check CPU usage",
                "Collect CPU hardware and utilization diagnostics",
            ),
        ],
    ),
    (
        ("memory usage", "check memory", "check ram"),
        [
            (
                "check_memory_usage",
                "Check memory usage",
                "Collect RAM and swap diagnostics",
            ),
        ],
    ),
    (
        ("system uptime", "check uptime"),
        [
            (
                "check_system_uptime",
                "Check system uptime",
                "Collect system uptime and boot time",
            ),
        ],
    ),
    (
        ("os info", "check os"),
        [
            (
                "check_os_info",
                "Check OS info",
                "Collect operating system and kernel information",
            ),
        ],
    ),
]


class BasePlanner(ABC):
    """Model-independent planner interface (replaceable by LLM planner in M3.2)."""

    @abstractmethod
    def generate_plan(
        self,
        objective: ObjectiveRecord,
        capabilities: list[WorkerCapability],
        version: int,
    ) -> ExecutionPlan:
        """Produce a draft ExecutionPlan for the given objective and capabilities."""


class DeterministicPlanner(BasePlanner):
    """Deterministic capability-driven planner for M3.1 (no LLM)."""

    @staticmethod
    def _find_worker_for_intent(
        intent: str, capabilities: list[WorkerCapability]
    ) -> WorkerCapability | None:
        for cap in capabilities:
            if cap.available and intent in cap.supported_intents:
                return cap
        return None

    def generate_plan(
        self,
        objective: ObjectiveRecord,
        capabilities: list[WorkerCapability],
        version: int,
    ) -> ExecutionPlan:
        # 1. Explicit metadata intent takes precedence if provided.
        meta_intent = objective.metadata.get("intent")
        if isinstance(meta_intent, str) and meta_intent.strip():
            intent = meta_intent.strip()
            cap = self._find_worker_for_intent(intent, capabilities)
            if cap is None:
                raise PlanningError(
                    f"Objective metadata intent '{intent}' is not supported by any available worker"
                )
            raw_params = objective.metadata.get("parameters", {})
            params: dict[str, Any] = raw_params if isinstance(raw_params, dict) else {}
            step = PlanStep(
                order=1,
                title=f"Execute {intent}",
                description=objective.description or objective.title,
                worker_id=cap.worker_id,
                intent=intent,
                parameters=params,
            )
            return ExecutionPlan(
                objective_id=objective.id,
                version=version,
                steps=[step],
                reasoning_summary=f"Deterministic metadata mapping to {cap.worker_id}.{intent}",
            )

        # 2. Match unambiguous title/description rules against available capabilities.
        text = f"{objective.title} {objective.description or ''}".lower()
        for phrases, step_specs in _DETERMINISTIC_RULES:
            if any(phrase in text for phrase in phrases):
                steps: list[PlanStep] = []
                prev_step_id = None
                for order, (intent, title, desc) in enumerate(step_specs, start=1):
                    cap = self._find_worker_for_intent(intent, capabilities)
                    if cap is None:
                        raise PlanningError(f"Matched intent '{intent}' has no available worker")
                    sid = uuid4()
                    steps.append(
                        PlanStep(
                            step_id=sid,
                            order=order,
                            title=title,
                            description=desc,
                            worker_id=cap.worker_id,
                            intent=intent,
                            depends_on=[prev_step_id] if prev_step_id is not None else [],
                        )
                    )
                    prev_step_id = sid
                return ExecutionPlan(
                    objective_id=objective.id,
                    version=version,
                    steps=steps,
                    reasoning_summary=(
                        f"Deterministic rule matched {len(steps)} step(s) for '{objective.title}'"
                    ),
                )

        raise PlanningError(
            f"Cannot deterministically map objective '{objective.title}' to any supported intent"
        )
