"""Read-only resource collectors for SystemWorker."""

from laptop.workers.system.resources.cpu import collect_cpu_info
from laptop.workers.system.resources.memory import collect_memory_info
from laptop.workers.system.resources.os_info import collect_os_info
from laptop.workers.system.resources.uptime import collect_uptime_info

__all__ = [
    "collect_cpu_info",
    "collect_memory_info",
    "collect_os_info",
    "collect_uptime_info",
]
