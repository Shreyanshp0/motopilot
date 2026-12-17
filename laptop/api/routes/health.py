"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from laptop.api.dependencies import AppContainer, get_container

router = APIRouter(tags=["health"])


@router.get("/health")
def health(container: AppContainer = Depends(get_container)) -> dict[str, object]:
    return {
        "status": "ok",
        "workers_registered": len(container.worker_registry.list_capabilities()),
        "operations_registered": len(container.operation_registry.list_operations()),
    }
