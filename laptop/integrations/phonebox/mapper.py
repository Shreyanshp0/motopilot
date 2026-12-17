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
    PhoneBoxStateResponse,
    SwapTelemetry,
    TelemetrySnapshot,
)

# PhoneBox reports memory/disk capacities in binary GiB (1 GiB = 1024^3 bytes).
GIB_TO_BYTES = 1024**3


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


# Allow small clock skew before treating a future timestamp as untrusted/stale.
MAX_FUTURE_SKEW_SECONDS = 5.0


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

    ts = _normalize_dt(pc.ts or state.ts or state.timestamp)
    has_gaps = any(val is None for val in (pc.cpuPct, pc.ramUsedGb, pc.ramTotalGb, pc.uptimeSec))
    freshness, age_seconds = assess_freshness(
        ts, max_age_seconds=max_age_seconds, now=now, has_partial_gaps=has_gaps
    )

    gpus = [
        GpuTelemetry(
            name=g.name,
            utilization_percent=g.utilPct,
            temperature_c=g.tempC,
            power_w=g.powerW,
            vram_used_bytes=gb_to_bytes(g.vramUsedGb),
            vram_total_bytes=gb_to_bytes(g.vramTotalGb),
        )
        for g in (pc.gpus or [])
    ]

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
            utilization_percent=pc.cpuPct,
            temperature_c=pc.cpuTemp,
            power_w=pc.cpuPower,
            model_name=pc.cpuModel,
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
            download_rate=pc.netDown,
            upload_rate=pc.netUp,
        ),
        uptime_seconds=pc.uptimeSec,
    )
