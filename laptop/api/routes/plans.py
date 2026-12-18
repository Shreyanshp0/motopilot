"""REST API routes for Supervisor ExecutionPlans."""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict

from laptop.api.dependencies import ContainerDep
from laptop.core.objective_models import ObjectiveNotFoundError
from laptop.supervisor.exceptions import (
    PlanningError,
    PlanNotFoundError,
    PlanValidationError,
)
from laptop.supervisor.models import ExecutionPlan
from laptop.supervisor.service import SupervisorService

router = APIRouter(tags=["plans"])


class PlanCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    validate_plan: bool = True


def _require_supervisor(container: ContainerDep) -> SupervisorService:
    svc = container.supervisor_service
    if svc is None:
        raise HTTPException(status_code=503, detail="Supervisor service is unavailable")
    return svc


@router.post(
    "/objectives/{objective_id}/plans",
    response_model=ExecutionPlan,
    status_code=status.HTTP_201_CREATED,
)
def create_objective_plan(
    objective_id: UUID,
    container: ContainerDep,
    body: PlanCreateRequest | None = None,
) -> ExecutionPlan:
    svc = _require_supervisor(container)
    should_validate = body.validate_plan if body is not None else True
    try:
        return svc.create_plan(objective_id, validate=should_validate)
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except (PlanningError, PlanValidationError) as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.get("/objectives/{objective_id}/plans", response_model=list[ExecutionPlan])
def list_objective_plans(objective_id: UUID, container: ContainerDep) -> list[ExecutionPlan]:
    svc = _require_supervisor(container)
    try:
        return svc.list_plans(objective_id)
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get("/plans/{plan_id}", response_model=ExecutionPlan)
def get_plan(plan_id: UUID, container: ContainerDep) -> ExecutionPlan:
    svc = _require_supervisor(container)
    plan = svc.get_plan(plan_id)
    if plan is None:
        raise HTTPException(status_code=404, detail="ExecutionPlan not found")
    return plan


@router.post("/plans/{plan_id}/validate", response_model=ExecutionPlan)
def validate_plan(plan_id: UUID, container: ContainerDep) -> ExecutionPlan:
    svc = _require_supervisor(container)
    try:
        return svc.validate_plan(plan_id)
    except PlanNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except PlanValidationError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
