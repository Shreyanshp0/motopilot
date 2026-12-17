"""Health endpoint."""

from __future__ import annotations

from fastapi import APIRouter

from laptop.api.dependencies import ContainerDep

router = APIRouter(tags=["health"])


@router.get("/health")
def health(container: ContainerDep) -> dict[str, object]:
    return {
        "status": "ok",
        "workers_registered": len(container.worker_registry.list_capabilities()),
        "operations_registered": len(container.operation_registry.list_operations()),
    }
