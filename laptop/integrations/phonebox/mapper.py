"""Mappers converting PhoneBox API payloads into normalized MotoPilot telemetry."""

from __future__ import annotations

from datetime import UTC, datetime

from laptop.integrations.phonebox.models import (
    CpuTelemetry,
    DiskTelemetry,
    FreshnessStatus,
    GpuTelemetry,
    MemoryTelemetry,
    NetworkTelemetry,
    PhoneBoxGpu,
    PhoneBoxStateResponse,
    SwapTelemetry,
    TelemetrySnapshot,
)

# PhoneBox reports memory/disk capacities in binary GiB (1 GiB = 1024^3 bytes).
GIB_TO_BYTES = 1024**3
# Allow small clock skew before treating a future timestamp as untrusted/stale.
MAX_FUTURE_SKEW_SECONDS = 5.0


def gb_to_bytes(value_gb: float | None) -> int | None:
    """Convert a GiB float to integer bytes, preserving None as unavailable."""
    if value_gb is None or value_gb < 0:
        return None
    return round(value_gb * GIB_TO_BYTES)


def _usage_pct(used: float | None, total: float | None) -> float | None:
    if used is None or total is None or total <= 0 or used < 0:
        return None
    return round((used / total) * 100.0, 2)


def _normalize_dt(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def assess_freshness(
    timestamp: datetime | None,
    max_age_seconds: int,
    now: datetime | None = None,
    has_partial_gaps: bool = False,
) -> tuple[FreshnessStatus, float | None]:
    """Classify snapshot freshness without assuming missing or future timestamps are fresh."""
    if timestamp is None:
        return (FreshnessStatus.PARTIAL if has_partial_gaps else FreshnessStatus.STALE), None
    current = now or datetime.now(UTC)
    norm_ts = _normalize_dt(timestamp)
    assert norm_ts is not None
    delta = (current - norm_ts).total_seconds()
    if delta < -MAX_FUTURE_SKEW_SECONDS:
        return FreshnessStatus.STALE, round(delta, 3)
    age = max(0.0, delta)
    if age > max_age_seconds:
        return FreshnessStatus.STALE, round(age, 3)
    if has_partial_gaps:
        return FreshnessStatus.PARTIAL, round(age, 3)
    return FreshnessStatus.FRESH, round(age, 3)


def _map_gpu(g: PhoneBoxGpu) -> GpuTelemetry:
    return GpuTelemetry(
        name=g.name,
        utilization_percent=g.utilPct if g.utilPct is not None else g.util,
        temperature_c=g.tempC if g.tempC is not None else g.temp,
        power_w=g.powerW if g.powerW is not None else g.power,
        vram_used_bytes=gb_to_bytes(g.vramUsedGb),
        vram_total_bytes=gb_to_bytes(g.vramTotalGb),
    )


def _collect_gpus(
    single_gpu: PhoneBoxGpu | None, gpu_list: list[PhoneBoxGpu] | None
) -> list[GpuTelemetry]:
    """Combine `pc.gpus[]` and `pc.gpu` without duplicating the same GPU."""
    mapped: list[GpuTelemetry] = []
    seen_keys: set[tuple[str | None, int | None]] = set()
    for raw in gpu_list or []:
        item = _map_gpu(raw)
        key = (item.name, item.vram_total_bytes)
        if key not in seen_keys:
            seen_keys.add(key)
            mapped.append(item)
    if single_gpu is not None:
        item = _map_gpu(single_gpu)
        key = (item.name, item.vram_total_bytes)
        if key not in seen_keys:
            seen_keys.add(key)
            mapped.append(item)
    return mapped


def map_state_to_snapshot(
    state: PhoneBoxStateResponse,
    max_age_seconds: int = 5,
    now: datetime | None = None,
) -> TelemetrySnapshot:
    """Map a PhoneBox `/api/state` response into a normalized TelemetrySnapshot."""
    pc = state.pc
    if pc is None:
        return TelemetrySnapshot(
            source="phonebox",
            timestamp=_normalize_dt(state.ts or state.timestamp),
            freshness=FreshnessStatus.UNAVAILABLE,
        )

    cpu_pct = pc.cpu if pc.cpu is not None else pc.cpuPct
    cpu_model = pc.cpuName if pc.cpuName is not None else pc.cpuModel
    net_down = pc.netDownBps if pc.netDownBps is not None else pc.netDown
    net_up = pc.netUpBps if pc.netUpBps is not None else pc.netUp

    ts = _normalize_dt(pc.ts or state.ts or state.timestamp)
    has_gaps = any(val is None for val in (cpu_pct, pc.ramUsedGb, pc.ramTotalGb, pc.uptimeSec))
    freshness, age_seconds = assess_freshness(
        ts, max_age_seconds=max_age_seconds, now=now, has_partial_gaps=has_gaps
    )

    gpus = _collect_gpus(pc.gpu, pc.gpus)
    disks = [
        DiskTelemetry(
            mount=d.mount or d.name,
            used_bytes=gb_to_bytes(d.usedGb),
            total_bytes=gb_to_bytes(d.totalGb),
            free_bytes=gb_to_bytes(d.freeGb),
            usage_percent=d.pct if d.pct is not None else _usage_pct(d.usedGb, d.totalGb),
        )
        for d in (pc.disks or [])
    ]

    return TelemetrySnapshot(
        source="phonebox",
        timestamp=ts,
        freshness=freshness,
        age_seconds=age_seconds,
        cpu=CpuTelemetry(
            utilization_percent=cpu_pct,
            temperature_c=pc.cpuTemp,
            power_w=pc.cpuPower,
            model_name=cpu_model,
        ),
        memory=MemoryTelemetry(
            used_bytes=gb_to_bytes(pc.ramUsedGb),
            total_bytes=gb_to_bytes(pc.ramTotalGb),
            usage_percent=_usage_pct(pc.ramUsedGb, pc.ramTotalGb),
        ),
        swap=SwapTelemetry(
            used_bytes=gb_to_bytes(pc.swapUsedGb),
            total_bytes=gb_to_bytes(pc.swapTotalGb),
            usage_percent=_usage_pct(pc.swapUsedGb, pc.swapTotalGb),
        ),
        gpus=gpus,
        disks=disks,
        network=NetworkTelemetry(
            download_bytes_per_sec=net_down,
            upload_bytes_per_sec=net_up,
        ),
        uptime_seconds=pc.uptimeSec,
    )
