"""RAM and swap memory collector using /proc/meminfo."""

from __future__ import annotations

from pathlib import Path
from typing import Any

PROC_MEMINFO = Path("/proc/meminfo")


def _parse_meminfo(meminfo_path: Path) -> dict[str, int]:
    """Parse /proc/meminfo fields into bytes."""
    if not meminfo_path.exists():
        raise FileNotFoundError(f"Memory info file not found: {meminfo_path}")

    fields: dict[str, int] = {}
    for line in meminfo_path.read_text(encoding="utf-8").splitlines():
        if ":" not in line:
            continue
        key, _, rest = line.partition(":")
        tokens = rest.strip().split()
        if not tokens:
            continue
        try:
            val = int(tokens[0])
        except ValueError as exc:
            raise ValueError(f"Malformed value for {key.strip()}: {tokens[0]!r}") from exc
        if val < 0:
            raise ValueError(f"Negative memory value for {key.strip()}: {val}")
        unit = tokens[1].lower() if len(tokens) > 1 else "kb"
        multiplier = 1024 if unit == "kb" else 1
        fields[key.strip()] = val * multiplier
    return fields


def collect_memory_info(meminfo_path: Path = PROC_MEMINFO) -> dict[str, Any]:
    """Collect RAM and swap usage in bytes and percentages."""
    fields = _parse_meminfo(meminfo_path)

    total_bytes = fields.get("MemTotal")
    if total_bytes is None or total_bytes <= 0:
        raise ValueError("Missing or zero MemTotal in /proc/meminfo")

    free_bytes = fields.get("MemFree", 0)
    buffers_bytes = fields.get("Buffers", 0)
    cached_bytes = fields.get("Cached", 0)

    if "MemAvailable" in fields:
        available_bytes = min(fields["MemAvailable"], total_bytes)
        available_source = "MemAvailable"
    else:
        # Fallback when MemAvailable is absent on older kernels
        available_bytes = min(free_bytes + buffers_bytes + cached_bytes, total_bytes)
        available_source = "MemFree+Buffers+Cached"

    used_bytes = max(0, total_bytes - available_bytes)
    usage_percent = round((used_bytes / total_bytes) * 100.0, 2)

    swap_total = fields.get("SwapTotal", 0)
    swap_free = min(fields.get("SwapFree", 0), swap_total)
    swap_used = max(0, swap_total - swap_free)
    swap_percent = round((swap_used / swap_total) * 100.0, 2) if swap_total > 0 else 0.0

    return {
        "total_bytes": total_bytes,
        "available_bytes": available_bytes,
        "available_source": available_source,
        "used_bytes": used_bytes,
        "free_bytes": free_bytes,
        "buffers_bytes": buffers_bytes,
        "cached_bytes": cached_bytes,
        "usage_percent": usage_percent,
        "swap_total_bytes": swap_total,
        "swap_used_bytes": swap_used,
        "swap_available_bytes": swap_free,
        "swap_usage_percent": swap_percent,
    }
