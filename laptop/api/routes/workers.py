"""Worker capability endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from laptop.api.dependencies import AppContainer, get_container
from laptop.api.schemas.worker import WorkerCapabilityResponse

router = APIRouter(tags=["workers"])


@router.get("/workers", response_model=list[WorkerCapabilityResponse])
def list_workers(
    container: AppContainer = Depends(get_container),
) -> list[WorkerCapabilityResponse]:
    return [
        WorkerCapabilityResponse(
            name=cap.name,
            description=cap.description,
            supported_intents=list(cap.supported_intents),
        )
        for cap in container.worker_registry.list_capabilities()
    ]
