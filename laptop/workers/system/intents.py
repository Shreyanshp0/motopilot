"""Centralized intent constants for SystemWorker."""

from __future__ import annotations

INTENT_GET_SYSTEM_INFO = "get_system_info"
INTENT_CHECK_CPU_USAGE = "check_cpu_usage"
INTENT_CHECK_MEMORY_USAGE = "check_memory_usage"
INTENT_CHECK_SYSTEM_UPTIME = "check_system_uptime"
INTENT_CHECK_OS_INFO = "check_os_info"

SYSTEM_INTENTS: tuple[str, ...] = (
    INTENT_GET_SYSTEM_INFO,
    INTENT_CHECK_CPU_USAGE,
    INTENT_CHECK_MEMORY_USAGE,
    INTENT_CHECK_SYSTEM_UPTIME,
    INTENT_CHECK_OS_INFO,
)
