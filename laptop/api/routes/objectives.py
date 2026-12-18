"""REST API routes for persistent Objectives and objective-task links."""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from laptop.api.dependencies import ContainerDep
from laptop.api.schemas.objective import (
    ObjectiveCreateRequest,
    ObjectiveResponse,
    ObjectiveTaskAttachRequest,
    ObjectiveTaskResponse,
    ObjectiveUpdateRequest,
)
from laptop.core.objective_models import (
    ObjectiveConflictError,
    ObjectiveNotFoundError,
    ObjectivePriority,
    ObjectiveRecord,
    ObjectiveStatus,
)
from laptop.core.objective_service import ObjectiveService

router = APIRouter(prefix="/objectives", tags=["objectives"])


def _require_service(container: ContainerDep) -> ObjectiveService:
    svc = container.objective_service
    if svc is None:
        raise HTTPException(status_code=503, detail="Objective service is unavailable")
    return svc


def _to_response(record: ObjectiveRecord) -> ObjectiveResponse:
    return ObjectiveResponse(
        id=record.id,
        title=record.title,
        description=record.description,
        status=record.status,
        priority=record.priority,
        progress=record.progress,
        metadata=record.metadata,
        created_at=record.created_at,
        updated_at=record.updated_at,
        started_at=record.started_at,
        completed_at=record.completed_at,
        cancelled_at=record.cancelled_at,
        failure_reason=record.failure_reason,
    )


@router.post("", response_model=ObjectiveResponse, status_code=status.HTTP_201_CREATED)
def create_objective(
    body: ObjectiveCreateRequest,
    container: ContainerDep,
) -> ObjectiveResponse:
    svc = _require_service(container)
    record = svc.create(
        title=body.title,
        description=body.description,
        priority=body.priority,
        metadata=body.metadata,
    )
    return _to_response(record)


@router.get("", response_model=list[ObjectiveResponse])
def list_objectives(
    container: ContainerDep,
    status_filter: Annotated[ObjectiveStatus | None, Query(alias="status")] = None,
    priority: Annotated[ObjectivePriority | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> list[ObjectiveResponse]:
    svc = _require_service(container)
    return [_to_response(r) for r in svc.list(status=status_filter, priority=priority, limit=limit)]


@router.get("/{objective_id}", response_model=ObjectiveResponse)
def get_objective(objective_id: UUID, container: ContainerDep) -> ObjectiveResponse:
    svc = _require_service(container)
    record = svc.get(objective_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Objective not found")
    return _to_response(record)


@router.patch("/{objective_id}", response_model=ObjectiveResponse)
def update_objective(
    objective_id: UUID,
    body: ObjectiveUpdateRequest,
    container: ContainerDep,
) -> ObjectiveResponse:
    svc = _require_service(container)
    try:
        updated = svc.update_metadata(
            objective_id,
            title=body.title,
            description=body.description,
            priority=body.priority,
            metadata=body.metadata,
        )
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _to_response(updated)


@router.post("/{objective_id}/start", response_model=ObjectiveResponse)
def start_objective(objective_id: UUID, container: ContainerDep) -> ObjectiveResponse:
    svc = _require_service(container)
    try:
        return _to_response(svc.start(objective_id))
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{objective_id}/pause", response_model=ObjectiveResponse)
def pause_objective(objective_id: UUID, container: ContainerDep) -> ObjectiveResponse:
    svc = _require_service(container)
    try:
        return _to_response(svc.pause(objective_id))
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{objective_id}/resume", response_model=ObjectiveResponse)
def resume_objective(objective_id: UUID, container: ContainerDep) -> ObjectiveResponse:
    svc = _require_service(container)
    try:
        return _to_response(svc.resume(objective_id))
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.post("/{objective_id}/cancel", response_model=ObjectiveResponse)
def cancel_objective(objective_id: UUID, container: ContainerDep) -> ObjectiveResponse:
    svc = _require_service(container)
    try:
        return _to_response(svc.cancel(objective_id))
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.get("/{objective_id}/tasks", response_model=list[ObjectiveTaskResponse])
def list_objective_tasks(
    objective_id: UUID, container: ContainerDep
) -> list[ObjectiveTaskResponse]:
    svc = _require_service(container)
    try:
        pairs = svc.list_tasks(objective_id)
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return [
        ObjectiveTaskResponse(
            objective_id=link.objective_id,
            task_id=link.task_id,
            task_order=link.task_order,
            created_at=link.created_at,
            intent=task.request.intent,
            state=task.state.value,
        )
        for link, task in pairs
    ]


@router.post("/{objective_id}/tasks/{task_id}", response_model=ObjectiveTaskResponse)
def attach_objective_task(
    objective_id: UUID,
    task_id: str,
    container: ContainerDep,
    body: ObjectiveTaskAttachRequest | None = None,
) -> ObjectiveTaskResponse:
    svc = _require_service(container)
    order = body.task_order if body is not None else None
    try:
        link = svc.attach_task(objective_id, task_id, task_order=order)
        task = container.task_service.get(task_id)
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return ObjectiveTaskResponse(
        objective_id=link.objective_id,
        task_id=link.task_id,
        task_order=link.task_order,
        created_at=link.created_at,
        intent=task.request.intent,
        state=task.state.value,
    )


@router.delete("/{objective_id}/tasks/{task_id}")
def detach_objective_task(
    objective_id: UUID,
    task_id: str,
    container: ContainerDep,
) -> dict[str, object]:
    svc = _require_service(container)
    try:
        removed = svc.detach_task(objective_id, task_id)
    except ObjectiveNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ObjectiveConflictError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if not removed:
        raise HTTPException(status_code=404, detail="Task association not found")
    return {"detached": True, "objective_id": str(objective_id), "task_id": task_id}
