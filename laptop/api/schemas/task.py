"""Pydantic schemas for task endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field

from laptop.core.models import AutonomyLevel, TaskSource


class TaskCreateRequest(BaseModel):
    request_id: str = Field(..., min_length=1, max_length=128)
    source: TaskSource = TaskSource.API
    intent: str = Field(..., min_length=1, max_length=128)
    transcript: str = Field(default="", max_length=4096)
    parameters: dict[str, Any] = Field(default_factory=dict)
    requested_autonomy: AutonomyLevel = AutonomyLevel.DIAGNOSE_AND_PROPOSE
    timeout_seconds: int = Field(default=60, ge=1, le=600)


class DiagnosticFindingResponse(BaseModel):
    component: str
    status: str
    summary: str
    details: dict[str, Any]


class ProposedActionResponse(BaseModel):
    action_id: str
    worker_name: str
    operation_name: str
    description: str
    permission_level: int
    operation_hash: str


class ActionResultResponse(BaseModel):
    action_id: str
    operation_name: str
    success: bool
    dry_run: bool
    exit_code: int | None
    stdout: str
    stderr: str
    error: str
    duration_ms: int


class TaskResponse(BaseModel):
    task_id: str
    request_id: str
    intent: str
    state: str
    approval_status: str
    worker_name: str | None
    error_message: str | None
    created_at: datetime
    updated_at: datetime
    diagnostics: list[DiagnosticFindingResponse] = Field(default_factory=list)
    proposed_actions: list[ProposedActionResponse] = Field(default_factory=list)
    action_results: list[ActionResultResponse] = Field(default_factory=list)
