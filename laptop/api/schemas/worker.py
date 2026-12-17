"""Pydantic schemas for worker capability endpoints."""

from __future__ import annotations

from pydantic import BaseModel, Field


class WorkerCapabilityResponse(BaseModel):
    worker_id: str
    name: str
    description: str
    supported_intents: list[str]
    operation_ids: list[str] = Field(default_factory=list)
    required_permissions: list[int] = Field(default_factory=list)
    supported_platforms: list[str] = Field(default_factory=list)
    required_binaries: list[str] = Field(default_factory=list)
    available: bool = True
    unavailable_reason: str | None = None
