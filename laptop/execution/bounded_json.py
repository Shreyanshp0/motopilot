"""Bounded, valid-JSON serialization for native diagnostic results."""

from __future__ import annotations

import json
from typing import Any


class SerializationError(ValueError):
    """Raised when a native diagnostic payload cannot be JSON-serialized."""


def encode_bounded_json(payload: Any, max_bytes: int) -> tuple[str, bool]:
    """Serialize payload into valid UTF-8 JSON strictly <= max_bytes.

    Returns (json_text, truncated).
    """
    if max_bytes <= 0:
        raise ValueError("max_bytes must be positive")

    try:
        envelope = {"truncated": False, "data": payload}
        encoded = json.dumps(envelope, separators=(",", ":"), ensure_ascii=False)
    except (TypeError, ValueError) as exc:
        raise SerializationError(f"Native result is not JSON-serializable: {exc}") from exc

    raw_bytes = encoded.encode("utf-8")
    if len(raw_bytes) <= max_bytes:
        return encoded, False

    original_bytes = len(raw_bytes)
    # Build a bounded truncated envelope without splitting multibyte UTF-8 characters.
    full_trunc = json.dumps(
        {
            "truncated": True,
            "original_bytes": original_bytes,
            "max_output_bytes": max_bytes,
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    if len(full_trunc.encode("utf-8")) <= max_bytes:
        return full_trunc, True

    minimal = json.dumps({"truncated": True}, separators=(",", ":"))
    if len(minimal.encode("utf-8")) <= max_bytes:
        return minimal, True

    raise SerializationError(
        f"max_output_bytes ({max_bytes}) is too small for structured JSON envelope"
    )
