"""Read-only API routes for querying the Android Mobile Worker."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from laptop.api.dependencies import ContainerDep
from laptop.integrations.mobile_worker import (
    MobileCapabilitiesResponse,
    MobileDeviceStatusResponse,
    MobileHealthResponse,
    MobileWorkerAuthError,
    MobileWorkerClient,
    MobileWorkerPayloadError,
    MobileWorkerSecurityError,
    MobileWorkerUnavailableError,
)

router = APIRouter(prefix="/mobile", tags=["mobile"])


def _require_mobile_client(container: ContainerDep) -> MobileWorkerClient:
    client = container.mobile_worker_client
    if client is None:
        raise HTTPException(
            status_code=503,
            detail="Android mobile worker integration is disabled",
        )
    return client


@router.get("/health", response_model=MobileHealthResponse)
async def mobile_health(container: ContainerDep) -> MobileHealthResponse:
    client = _require_mobile_client(container)
    try:
        return await client.get_health()
    except MobileWorkerUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Android mobile worker is unavailable") from exc
    except (MobileWorkerPayloadError, MobileWorkerSecurityError) as exc:
        raise HTTPException(
            status_code=502, detail="Invalid response from Android mobile worker"
        ) from exc


@router.get("/capabilities", response_model=MobileCapabilitiesResponse)
async def mobile_capabilities(container: ContainerDep) -> MobileCapabilitiesResponse:
    client = _require_mobile_client(container)
    try:
        return await client.get_capabilities()
    except MobileWorkerAuthError as exc:
        raise HTTPException(
            status_code=502, detail="Android mobile worker authentication failed"
        ) from exc
    except MobileWorkerUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Android mobile worker is unavailable") from exc
    except (MobileWorkerPayloadError, MobileWorkerSecurityError) as exc:
        raise HTTPException(
            status_code=502, detail="Invalid response from Android mobile worker"
        ) from exc


@router.get("/device/status", response_model=MobileDeviceStatusResponse)
async def mobile_device_status(container: ContainerDep) -> MobileDeviceStatusResponse:
    client = _require_mobile_client(container)
    try:
        return await client.get_device_status()
    except MobileWorkerAuthError as exc:
        raise HTTPException(
            status_code=502, detail="Android mobile worker authentication failed"
        ) from exc
    except MobileWorkerUnavailableError as exc:
        raise HTTPException(status_code=503, detail="Android mobile worker is unavailable") from exc
    except (MobileWorkerPayloadError, MobileWorkerSecurityError) as exc:
        raise HTTPException(
            status_code=502, detail="Invalid response from Android mobile worker"
        ) from exc
