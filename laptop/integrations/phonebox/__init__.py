"""PhoneBox Agent read-only telemetry integration."""

from laptop.integrations.phonebox.client import PhoneBoxClient, validate_loopback_url
from laptop.integrations.phonebox.exceptions import (
    PhoneBoxError,
    PhoneBoxPayloadError,
    PhoneBoxSecurityError,
    PhoneBoxUnavailableError,
)
from laptop.integrations.phonebox.mapper import GIB_TO_BYTES, gb_to_bytes, map_state_to_snapshot
from laptop.integrations.phonebox.models import (
    FreshnessStatus,
    PhoneBoxProcessDetail,
    PhoneBoxProcessGroup,
    PhoneBoxStateResponse,
    TelemetrySnapshot,
)

__all__ = [
    "GIB_TO_BYTES",
    "FreshnessStatus",
    "PhoneBoxClient",
    "PhoneBoxError",
    "PhoneBoxPayloadError",
    "PhoneBoxProcessDetail",
    "PhoneBoxProcessGroup",
    "PhoneBoxSecurityError",
    "PhoneBoxStateResponse",
    "PhoneBoxUnavailableError",
    "TelemetrySnapshot",
    "gb_to_bytes",
    "map_state_to_snapshot",
    "validate_loopback_url",
]
