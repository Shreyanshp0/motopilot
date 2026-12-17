"""Operating system and kernel information collector."""

from __future__ import annotations

import os
import platform
from pathlib import Path
from typing import Any

OS_RELEASE_PATH = Path("/etc/os-release")


def _parse_os_release(path: Path) -> dict[str, str]:
    if not path.exists():
        return {}
    data: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        key, _, val = stripped.partition("=")
        val = val.strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        data[key.strip()] = val
    return data


def collect_os_info(os_release_path: Path = OS_RELEASE_PATH) -> dict[str, Any]:
    """Collect non-sensitive OS, distribution, and kernel information."""
    release = _parse_os_release(os_release_path)
    uname = os.uname()
    return {
        "os_name": platform.system() or uname.sysname,
        "distro_id": release.get("ID", "unknown"),
        "distro_name": release.get("PRETTY_NAME") or release.get("NAME") or "unknown",
        "distro_version": release.get("VERSION_ID") or release.get("VERSION") or "unknown",
        "kernel_release": uname.release,
        "kernel_architecture": uname.machine,
        "hostname": uname.nodename,
    }
