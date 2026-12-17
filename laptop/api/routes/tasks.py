"""Task submission, status, cancellation, and SSE event routes."""

from __future__ import annotations

import json
import queue
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import StreamingResponse

from laptop.api.dependencies import AppContainer, get_container
from laptop.api.schemas.task import (
    ActionResultResponse,
    DiagnosticFindingResponse,
    ProposedActionResponse,
    TaskCreateRequest,
    TaskResponse,
)
from laptop.core.models import TaskRecord, TaskRequest
from laptop.core.orchestrator import OrchestratorError
from laptop.core.task_states import is_terminal_state

router = APIRouter(prefix="/tasks", tags=["tasks"])


def _to_response(task: TaskRecord) -> TaskResponse:
    return TaskResponse(
        task_id=task.task_id,
        request_id=task.request.request_id,
        intent=task.request.intent,
        state=task.state.value,
        approval_status=task.approval_status.value,
        worker_name=task.worker_name,
        error_message=task.error_message,
        created_at=task.created_at,
        updated_at=task.updated_at,
        diagnostics=[
            DiagnosticFindingResponse(
                component=d.component,
                status=d.status,
                summary=d.summary,
                details=d.details,
            )
            for d in task.diagnostics
        ],
        proposed_actions=[
            ProposedActionResponse(
                action_id=a.action_id,
                worker_name=a.worker_name,
                operation_name=a.operation_name,
                description=a.description,
                permission_level=int(a.permission_level),
                operation_hash=a.operation_hash,
            )
            for a in task.proposed_actions
        ],
        action_results=[
            ActionResultResponse(
                action_id=r.action_id,
                operation_name=r.operation_name,
                success=r.success,
                dry_run=r.dry_run,
                exit_code=r.exit_code,
                stdout=r.stdout,
                stderr=r.stderr,
                error=r.error,
                duration_ms=r.duration_ms,
            )
            for r in task.action_results
        ],
    )


@router.post("", response_model=TaskResponse, status_code=status.HTTP_201_CREATED)
def create_task(
    body: TaskCreateRequest,
    response: Response,
    container: AppContainer = Depends(get_container),
) -> TaskResponse:
    req = TaskRequest(
        request_id=body.request_id,
        source=body.source,
        intent=body.intent,
        transcript=body.transcript,
        parameters=body.parameters,
        requested_autonomy=body.requested_autonomy,
        timeout_seconds=body.timeout_seconds,
    )
    task, created = container.orchestrator.submit_and_run(req)
    if not created:
        response.status_code = status.HTTP_200_OK
    return _to_response(task)


@router.get("/{task_id}", response_model=TaskResponse)
def get_task(
    task_id: str,
    container: AppContainer = Depends(get_container),
) -> TaskResponse:
    task = container.task_service.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")
    return _to_response(task)


@router.post("/{task_id}/cancel", response_model=TaskResponse)
def cancel_task(
    task_id: str,
    container: AppContainer = Depends(get_container),
) -> TaskResponse:
    try:
        task = container.orchestrator.cancel_task(task_id)
    except OrchestratorError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _to_response(task)


@router.get("/{task_id}/events")
def stream_task_events(
    task_id: str,
    container: AppContainer = Depends(get_container),
) -> StreamingResponse:
    task = container.task_service.get(task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="Task not found")

    def _event_stream() -> Iterator[str]:
        initial = {"task_id": task.task_id, "event_type": "snapshot", "state": task.state.value}
        yield f"data: {json.dumps(initial)}\n\n"
        if is_terminal_state(task.state):
            return
        with container.task_service.subscribe(task_id) as q:
            while True:
                try:
                    ev = q.get(timeout=15.0)
                    payload = {
                        "task_id": ev.task_id,
                        "event_type": ev.event_type,
                        "state": ev.state,
                        "payload": ev.payload,
                    }
                    yield f"data: {json.dumps(payload)}\n\n"
                    if ev.state in {"COMPLETED", "FAILED", "CANCELLED", "REQUIRES_MANUAL_INTERVENTION"}:
                        break
                except queue.Empty:
                    yield ": keepalive\n\n"

    return StreamingResponse(_event_stream(), media_type="text/event-stream")
