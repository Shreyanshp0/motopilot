"""Pydantic schemas for worker capability endpoints."""

from __future__ import annotations

from pydantic import BaseModel


class WorkerCapabilityResponse(BaseModel):
    name: str
    description: str
    supported_intents: list[str]
