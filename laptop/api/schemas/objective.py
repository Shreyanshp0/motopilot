"""Pydantic request and response schemas for Objective endpoints."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from laptop.core.objective_models import ObjectivePriority, ObjectiveStatus


class ObjectiveCreateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(..., min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=2048)
    priority: ObjectivePriority = ObjectivePriority.NORMAL
    metadata: dict[str, Any] = Field(default_factory=dict)


class ObjectiveUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=256)
    description: str | None = Field(default=None, max_length=2048)
    priority: ObjectivePriority | None = None
    metadata: dict[str, Any] | None = None


class ObjectiveResponse(BaseModel):
    id: UUID
    title: str
    description: str | None
    status: ObjectiveStatus
    priority: ObjectivePriority
    progress: int
    metadata: dict[str, Any]
    created_at: datetime
    updated_at: datetime
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    failure_reason: str | None


class ObjectiveTaskAttachRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    task_order: int | None = Field(default=None, ge=1)


class ObjectiveTaskResponse(BaseModel):
    objective_id: UUID
    task_id: str
    task_order: int
    created_at: datetime
    intent: str
    state: str
