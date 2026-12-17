"""Approval listing and decision routes."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from laptop.api.dependencies import AppContainer, get_container
from laptop.api.schemas.approval import ApprovalDecisionRequest, ApprovalResponse
from laptop.core.orchestrator import OrchestratorError
from laptop.security.permissions import ApprovalError

router = APIRouter(tags=["approvals"])


@router.get("/tasks/{task_id}/approvals", response_model=list[ApprovalResponse])
def list_task_approvals(
    task_id: str,
    container: AppContainer = Depends(get_container),
) -> list[ApprovalResponse]:
    if container.task_service.get(task_id) is None:
        raise HTTPException(status_code=404, detail="Task not found")
    tokens = container.approval_repo.list_for_task(task_id)
    return [
        ApprovalResponse(
            token_id=t.token_id,
            task_id=t.task_id,
            action_id=t.action_id,
            operation_hash=t.operation_hash,
            status=t.status.value,
            consumed=t.consumed,
            created_at=t.created_at,
            expires_at=t.expires_at,
        )
        for t in tokens
    ]


@router.post("/approvals/{token_id}/decision")
def decide_approval(
    token_id: str,
    body: ApprovalDecisionRequest,
    container: AppContainer = Depends(get_container),
) -> dict[str, object]:
    try:
        token = container.approval_repo.get(token_id)
        task = container.orchestrator.handle_approval_decision(
            task_id=token.task_id,
            token_id=token_id,
            approved=body.approved,
            decided_by=body.decided_by,
        )
    except ApprovalError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except OrchestratorError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc

    return {
        "task_id": task.task_id,
        "state": task.state.value,
        "approval_status": task.approval_status.value,
    }
