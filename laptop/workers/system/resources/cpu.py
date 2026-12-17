"""CPU hardware, load average, and bounded two-sample utilization collector."""

from __future__ import annotations

import os
import platform
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

PROC_STAT = Path("/proc/stat")
PROC_CPUINFO = Path("/proc/cpuinfo")


def _read_proc_stat_counters(stat_path: Path) -> tuple[int, int]:
    """Return (idle_all, total) CPU jiffies from /proc/stat."""
    if not stat_path.exists():
        raise FileNotFoundError(f"CPU stat file not found: {stat_path}")
    for line in stat_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("cpu "):
            parts = line.split()[1:]
            if len(parts) < 4:
                raise ValueError("Malformed /proc/stat cpu line: fewer than 4 counters")
            try:
                nums = [int(p) for p in parts]
            except ValueError as exc:
                raise ValueError(f"Malformed /proc/stat counter: {exc}") from exc
            if any(n < 0 for n in nums):
                raise ValueError("Negative CPU counter in /proc/stat")
            idle = nums[3]
            iowait = nums[4] if len(nums) > 4 else 0
            idle_all = idle + iowait
            total = sum(nums)
            return idle_all, total
    raise ValueError("Missing aggregate 'cpu ' line in /proc/stat")


def _read_cpuinfo(cpuinfo_path: Path) -> tuple[str | None, int | None]:
    """Extract (model_name, logical_count) from /proc/cpuinfo if available."""
    if not cpuinfo_path.exists():
        return None, None
    model_name: str | None = None
    proc_count = 0
    for line in cpuinfo_path.read_text(encoding="utf-8", errors="replace").splitlines():
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        k = key.strip().lower()
        v = val.strip()
        if k == "processor":
            proc_count += 1
        elif (
            model_name is None
            and k in ("model name", "hardware", "processor")
            and v
            and not v.isdigit()
        ):
            model_name = v
    return model_name, (proc_count if proc_count > 0 else None)


def collect_cpu_info(
    sample_interval_ms: int = 200,
    stat_path: Path = PROC_STAT,
    cpuinfo_path: Path = PROC_CPUINFO,
    sleep_fn: Callable[[float], None] = time.sleep,
) -> dict[str, Any]:
    """Collect CPU hardware info, load average, and two-sample utilization."""
    if sample_interval_ms < 100 or sample_interval_ms > 1000:
        raise ValueError("sample_interval_ms must be between 100 and 1000")

    idle1, total1 = _read_proc_stat_counters(stat_path)
    sleep_fn(sample_interval_ms / 1000.0)
    idle2, total2 = _read_proc_stat_counters(stat_path)

    total_delta = total2 - total1
    idle_delta = idle2 - idle1
    if total_delta <= 0:
        raise ValueError(f"Invalid CPU counter total delta: {total_delta}")
    if idle_delta < 0 or idle_delta > total_delta:
        raise ValueError(
            f"Invalid CPU counter idle delta: idle_delta={idle_delta}, total_delta={total_delta}"
        )

    utilization = round(100.0 * (1.0 - (idle_delta / total_delta)), 2)

    model_name, cpuinfo_count = _read_cpuinfo(cpuinfo_path)
    logical_count = cpuinfo_count or os.cpu_count()

    load_avg: list[float] | None = None
    try:
        load_avg = [round(x, 2) for x in os.getloadavg()]
    except (OSError, AttributeError):
        load_avg = None

    return {
        "logical_cpus": logical_count,
        "model_name": model_name or "unknown",
        "architecture": platform.machine() or "unknown",
        "utilization_percent": utilization,
        "sample_interval_ms": sample_interval_ms,
        "load_average": load_avg,
        "counters": {"total_delta": total_delta, "idle_delta": idle_delta},
    }
