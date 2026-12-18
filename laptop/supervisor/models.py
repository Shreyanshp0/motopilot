"""Strict Pydantic models for Supervisor execution plans and steps."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator

from laptop.security.permissions import utc_now

FORBIDDEN_PARAM_KEYS: frozenset[str] = frozenset(
    {"command", "shell", "argv", "command_builder", "executable", "script"}
)


class PlanStatus(str, Enum):
    DRAFT = "draft"
    VALIDATED = "validated"
    APPROVED = "approved"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class PlanStepStatus(str, Enum):
    PENDING = "pending"
    READY = "ready"
    SUBMITTED = "submitted"
    AWAITING_APPROVAL = "awaiting_approval"
    EXECUTING = "executing"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class PlanStep(BaseModel):
    """Single planned worker step within an ExecutionPlan."""

    model_config = ConfigDict(extra="forbid")

    step_id: UUID = Field(default_factory=uuid4)
    order: int = Field(..., ge=1, le=100)
    title: str = Field(..., min_length=1, max_length=256)
    description: str = Field(..., min_length=1, max_length=1024)
    worker_id: str = Field(..., min_length=1, max_length=64)
    intent: str = Field(..., min_length=1, max_length=128)
    parameters: dict[str, Any] = Field(default_factory=dict)
    depends_on: list[UUID] = Field(default_factory=list, max_length=20)
    status: PlanStepStatus = PlanStepStatus.PENDING
    task_id: str | None = Field(default=None, max_length=128)

    @field_validator("parameters")
    @classmethod
    def _reject_executable_parameter_keys(cls, value: dict[str, Any]) -> dict[str, Any]:
        bad_keys = FORBIDDEN_PARAM_KEYS.intersection(k.lower() for k in value)
        if bad_keys:
            raise ValueError(
                f"Forbidden executable parameter keys in plan step: {sorted(bad_keys)}"
            )
        return value


class ExecutionPlan(BaseModel):
    """Structured, persistent execution plan for an Objective."""

    model_config = ConfigDict(extra="forbid")

    plan_id: UUID = Field(default_factory=uuid4)
    objective_id: UUID
    version: int = Field(..., ge=1)
    status: PlanStatus = PlanStatus.DRAFT
    steps: list[PlanStep] = Field(default_factory=list, max_length=50)
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    reasoning_summary: str | None = Field(default=None, max_length=1024)
    validation_errors: list[str] = Field(default_factory=list, max_length=50)
