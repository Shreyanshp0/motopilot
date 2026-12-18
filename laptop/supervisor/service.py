"""SupervisorService coordinating objective lookup, planning, validation, and persistence."""

from __future__ import annotations

import heapq
from uuid import UUID

from laptop.core.objective_models import ObjectiveNotFoundError
from laptop.security.permissions import utc_now
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.plan_repository import PlanRepository
from laptop.supervisor.capability_resolver import CapabilityResolver
from laptop.supervisor.exceptions import PlanNotFoundError, PlanValidationError
from laptop.supervisor.models import ExecutionPlan, PlanStatus, PlanStep
from laptop.supervisor.planner import BasePlanner


def validate_plan_dependencies(steps: list[PlanStep]) -> list[str]:
    """Validate step IDs, orders, dependencies, and run deterministic topological sort."""
    errors: list[str] = []
    if not steps:
        return ["Plan must contain at least one step"]

    step_by_id: dict[UUID, PlanStep] = {}
    seen_orders: set[int] = set()
    for step in steps:
        if step.step_id in step_by_id:
            errors.append(f"Duplicate step_id: {step.step_id}")
        step_by_id[step.step_id] = step
        if step.order in seen_orders:
            errors.append(f"Duplicate step order: {step.order}")
        seen_orders.add(step.order)

    if errors:
        return errors

    dependents: dict[UUID, list[UUID]] = {s.step_id: [] for s in steps}
    in_degree: dict[UUID, int] = {s.step_id: 0 for s in steps}

    for step in steps:
        seen_deps: set[UUID] = set()
        for dep_id in step.depends_on:
            if dep_id == step.step_id:
                errors.append(f"Step {step.order} ({step.step_id}) cannot depend on itself")
                continue
            if dep_id in seen_deps:
                errors.append(f"Step {step.order} has duplicate dependency {dep_id}")
                continue
            seen_deps.add(dep_id)
            dep_step = step_by_id.get(dep_id)
            if dep_step is None:
                errors.append(f"Step {step.order} depends on missing step {dep_id}")
                continue
            if dep_step.order >= step.order:
                errors.append(f"Step {step.order} depends on step {dep_step.order} with >= order")
            dependents[dep_id].append(step.step_id)
            in_degree[step.step_id] += 1

    if errors:
        return errors

    # Deterministic Kahn's algorithm ordered by (step.order, str(step_id)).
    heap: list[tuple[int, str, UUID]] = [
        (s.order, str(s.step_id), s.step_id) for s in steps if in_degree[s.step_id] == 0
    ]
    heapq.heapify(heap)
    visited = 0
    while heap:
        _, _, cur_id = heapq.heappop(heap)
        visited += 1
        for nxt_id in dependents[cur_id]:
            in_degree[nxt_id] -= 1
            if in_degree[nxt_id] == 0:
                nxt = step_by_id[nxt_id]
                heapq.heappush(heap, (nxt.order, str(nxt_id), nxt_id))

    if visited != len(steps):
        errors.append("Cyclic dependency detected in execution plan")

    return errors


class SupervisorService:
    """Model-independent Supervisor coordinating capability discovery, planning, and validation."""

    def __init__(
        self,
        objective_repo: ObjectiveRepository,
        plan_repo: PlanRepository,
        capability_resolver: CapabilityResolver,
        planner: BasePlanner,
        audit_repo: AuditRepository,
    ) -> None:
        self._objectives = objective_repo
        self._plans = plan_repo
        self._resolver = capability_resolver
        self._planner = planner
        self._audit = audit_repo

    def collect_validation_errors(self, plan: ExecutionPlan) -> list[str]:
        """Validate structure, dependencies, capabilities, and parameters without mutating."""
        errors = validate_plan_dependencies(plan.steps)
        for step in plan.steps:
            try:
                self._resolver.validate_step_parameters(
                    step.worker_id, step.intent, step.parameters
                )
            except PlanValidationError as exc:
                errors.append(str(exc))
        return errors

    def create_plan(self, objective_id: UUID, *, validate: bool = True) -> ExecutionPlan:
        """Generate, optionally validate, and persist a new ExecutionPlan version."""
        objective = self._objectives.get_by_id(objective_id)
        if objective is None:
            raise ObjectiveNotFoundError(f"Objective not found: {objective_id}")

        capabilities = self._resolver.list_available_capabilities()
        version = self._plans.next_version(objective_id)
        plan = self._planner.generate_plan(objective, capabilities, version)

        if validate:
            errors = self.collect_validation_errors(plan)
            if errors:
                raise PlanValidationError("; ".join(errors))
            plan = plan.model_copy(update={"status": PlanStatus.VALIDATED, "validation_errors": []})

        self._plans.create(plan)
        self._audit.record(
            event_type="plan.created",
            actor="supervisor",
            details={
                "plan_id": str(plan.plan_id),
                "objective_id": str(objective_id),
                "version": plan.version,
                "status": plan.status.value,
                "step_count": len(plan.steps),
            },
        )
        return plan

    def get_plan(self, plan_id: UUID) -> ExecutionPlan | None:
        return self._plans.get_by_id(plan_id)

    def list_plans(self, objective_id: UUID) -> list[ExecutionPlan]:
        if self._objectives.get_by_id(objective_id) is None:
            raise ObjectiveNotFoundError(f"Objective not found: {objective_id}")
        return self._plans.list_for_objective(objective_id)

    def validate_plan(self, plan_id: UUID) -> ExecutionPlan:
        """Validate a persisted plan; invalid plans remain DRAFT with recorded errors."""
        plan = self._plans.get_by_id(plan_id)
        if plan is None:
            raise PlanNotFoundError(f"ExecutionPlan not found: {plan_id}")

        errors = self.collect_validation_errors(plan)
        now = utc_now()
        if errors:
            self._plans.update_validation(
                plan_id,
                status=PlanStatus.DRAFT,
                validation_errors=errors,
                updated_at=now,
            )
            raise PlanValidationError("; ".join(errors))

        updated = self._plans.update_validation(
            plan_id,
            status=PlanStatus.VALIDATED,
            validation_errors=[],
            updated_at=now,
        )
        self._audit.record(
            event_type="plan.validated",
            actor="supervisor",
            details={"plan_id": str(plan_id), "objective_id": str(plan.objective_id)},
        )
        return updated
