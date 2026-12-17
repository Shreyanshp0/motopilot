"""Pydantic schemas for approval endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class ApprovalResponse(BaseModel):
    token_id: str
    task_id: str
    action_id: str
    operation_hash: str
    status: str
    consumed: bool
    created_at: datetime
    expires_at: datetime


class ApprovalDecisionRequest(BaseModel):
    approved: bool
    decided_by: str = Field(default="user", min_length=1, max_length=64)
