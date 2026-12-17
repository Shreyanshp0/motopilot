"""Typed Pydantic models for PhoneBox API responses and normalized MotoPilot telemetry."""

from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class FreshnessStatus(str, Enum):
    FRESH = "fresh"
    STALE = "stale"
    PARTIAL = "partial"
    UNAVAILABLE = "unavailable"


class PhoneBoxGpu(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str | None = None
    utilPct: float | None = None
    util: float | None = None
    tempC: float | None = None
    temp: float | None = None
    powerW: float | None = None
    power: float | None = None
    vramUsedGb: float | None = None
    vramTotalGb: float | None = None


class PhoneBoxDisk(BaseModel):
    model_config = ConfigDict(extra="ignore")

    mount: str | None = None
    name: str | None = None
    usedGb: float | None = None
    totalGb: float | None = None
    freeGb: float | None = None
    pct: float | None = None


class PhoneBoxPcState(BaseModel):
    """Subset of PhoneBox's `pc` telemetry object consumed by MotoPilot."""

    model_config = ConfigDict(extra="ignore")

    ts: datetime | None = None
    # Live PhoneBox fields: cpu, cpuName, cpuTemp, netDownBps, netUpBps, gpu, gpus[]
    cpu: float | None = None
    cpuPct: float | None = None
    cpuTemp: float | None = None
    cpuPower: float | None = None
    cpuName: str | None = None
    cpuModel: str | None = None
    ramUsedGb: float | None = None
    ramTotalGb: float | None = None
    swapUsedGb: float | None = None
    swapTotalGb: float | None = None
    uptimeSec: float | None = None
    netDownBps: float | None = None
    netUpBps: float | None = None
    netDown: float | None = None
    netUp: float | None = None
    gpu: PhoneBoxGpu | None = None
    gpus: list[PhoneBoxGpu] | None = None
    disks: list[PhoneBoxDisk] | None = None


class PhoneBoxStateResponse(BaseModel):
    """Top-level `/api/state` response from PhoneBox Agent."""

    model_config = ConfigDict(extra="ignore")

    ts: datetime | None = None
    timestamp: datetime | None = None
    pc: PhoneBoxPcState | None = None


class PhoneBoxProcessGroup(BaseModel):
    """Process group entry from `/api/procs`."""

    model_config = ConfigDict(extra="ignore")

    group: str | None = None
    name: str | None = None
    count: int | None = None
    cpuPct: float | None = None
    memMb: float | None = None
    rssMb: float | None = None


class PhoneBoxProcessDetail(BaseModel):
    """Process detail entry from `/api/procs/detail` (excludes command-line args)."""

    model_config = ConfigDict(extra="ignore")

    pid: int
    name: str
    cpuPct: float | None = None
    memMb: float | None = None
    rssMb: float | None = None


class CpuTelemetry(BaseModel):
    utilization_percent: float | None = None
    temperature_c: float | None = None
    power_w: float | None = None
    model_name: str | None = None


class MemoryTelemetry(BaseModel):
    used_bytes: int | None = None
    total_bytes: int | None = None
    usage_percent: float | None = None


class SwapTelemetry(BaseModel):
    used_bytes: int | None = None
    total_bytes: int | None = None
    usage_percent: float | None = None


class GpuTelemetry(BaseModel):
    name: str | None = None
    utilization_percent: float | None = None
    temperature_c: float | None = None
    power_w: float | None = None
    vram_used_bytes: int | None = None
    vram_total_bytes: int | None = None


class DiskTelemetry(BaseModel):
    mount: str | None = None
    used_bytes: int | None = None
    total_bytes: int | None = None
    free_bytes: int | None = None
    usage_percent: float | None = None


class NetworkTelemetry(BaseModel):
    """Network throughput in bytes/second (not bits/second)."""

    download_bytes_per_sec: float | None = None
    upload_bytes_per_sec: float | None = None


class TelemetrySnapshot(BaseModel):
    """Normalized MotoPilot telemetry snapshot mapped from PhoneBox."""

    source: str = "phonebox"
    timestamp: datetime | None = None
    freshness: FreshnessStatus
    age_seconds: float | None = None
    cpu: CpuTelemetry = Field(default_factory=CpuTelemetry)
    memory: MemoryTelemetry = Field(default_factory=MemoryTelemetry)
    swap: SwapTelemetry = Field(default_factory=SwapTelemetry)
    gpus: list[GpuTelemetry] = Field(default_factory=list)
    disks: list[DiskTelemetry] = Field(default_factory=list)
    network: NetworkTelemetry = Field(default_factory=NetworkTelemetry)
    uptime_seconds: float | None = None
