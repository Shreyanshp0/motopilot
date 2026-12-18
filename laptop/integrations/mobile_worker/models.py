"""Typed Pydantic models for the Android Mobile Worker HTTP API."""

from __future__ import annotations

from pydantic import AliasChoices, BaseModel, ConfigDict, Field


class MobileHealthResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    status: str
    name: str | None = None
    version: str | None = None


class MobileCapabilitiesResponse(BaseModel):
    model_config = ConfigDict(extra="ignore")

    worker: str
    version: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    architecture: str | None = None


class MobileMemoryStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_bytes: int | None = Field(default=None, ge=0)
    available_bytes: int | None = Field(default=None, ge=0)
    free_bytes: int | None = Field(default=None, ge=0)
    swap_total_bytes: int | None = Field(default=None, ge=0)
    swap_free_bytes: int | None = Field(default=None, ge=0)


class MobileStorageStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    total_bytes: int | None = Field(default=None, ge=0)
    used_bytes: int | None = Field(default=None, ge=0)
    free_bytes: int | None = Field(default=None, ge=0)


class MobileBatteryStatus(BaseModel):
    model_config = ConfigDict(extra="ignore")

    health: str | None = None
    status: str | None = None
    temperature: float | None = None
    voltage: float | None = None
    percentage: int | float | None = Field(default=None, ge=0, le=100)


class MobileDeviceStatusResponse(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    model: str | None = Field(
        default=None,
        validation_alias=AliasChoices("device", "model"),
    )
    android_version: str | None = Field(
        default=None,
        validation_alias=AliasChoices("android", "android_version"),
    )
    memory: MobileMemoryStatus = Field(default_factory=MobileMemoryStatus)
    storage: MobileStorageStatus = Field(default_factory=MobileStorageStatus)
    battery: MobileBatteryStatus = Field(default_factory=MobileBatteryStatus)
