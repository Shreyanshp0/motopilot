"""Worker capability endpoints."""

from __future__ import annotations

from fastapi import APIRouter

from laptop.api.dependencies import ContainerDep
from laptop.api.schemas.worker import WorkerCapabilityResponse

router = APIRouter(tags=["workers"])


@router.get("/workers", response_model=list[WorkerCapabilityResponse])
def list_workers(
    container: ContainerDep,
) -> list[WorkerCapabilityResponse]:
    return [
        WorkerCapabilityResponse(
            worker_id=cap.worker_id,
            name=cap.name,
            description=cap.description,
            supported_intents=list(cap.supported_intents),
            operation_ids=list(cap.operation_ids),
            required_permissions=[int(p) for p in cap.required_permissions],
            supported_platforms=list(cap.supported_platforms),
            required_binaries=list(cap.required_binaries),
            available=cap.available,
            unavailable_reason=cap.unavailable_reason,
        )
        for cap in container.worker_registry.list_capabilities()
    ]
