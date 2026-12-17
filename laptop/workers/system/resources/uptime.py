"""System uptime collector using /proc/uptime."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PROC_UPTIME = Path("/proc/uptime")


def format_uptime(seconds: float) -> str:
    """Format uptime seconds into a concise human-readable string."""
    total = int(seconds)
    days, rem = divmod(total, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, secs = divmod(rem, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days}d")
    if hours or days:
        parts.append(f"{hours}h")
    if minutes or hours or days:
        parts.append(f"{minutes}m")
    parts.append(f"{secs}s")
    return " ".join(parts)


def collect_uptime_info(
    uptime_path: Path = PROC_UPTIME,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Collect system uptime in seconds, human-readable form, and UTC boot time."""
    if not uptime_path.exists():
        raise FileNotFoundError(f"Uptime file not found: {uptime_path}")
    raw = uptime_path.read_text(encoding="utf-8").strip()
    parts = raw.split()
    if not parts:
        raise ValueError("Empty /proc/uptime")
    try:
        uptime_seconds = float(parts[0])
    except ValueError as exc:
        raise ValueError(f"Malformed /proc/uptime value: {parts[0]!r}") from exc
    if uptime_seconds < 0:
        raise ValueError(f"Negative uptime value: {uptime_seconds}")

    current = now or datetime.now(UTC)
    boot_time = current - timedelta(seconds=uptime_seconds)
    return {
        "uptime_seconds": round(uptime_seconds, 2),
        "human_readable": format_uptime(uptime_seconds),
        "boot_time_utc": boot_time.isoformat(),
    }
