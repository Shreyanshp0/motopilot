"""Exceptions for the PhoneBox telemetry integration."""

from __future__ import annotations


class PhoneBoxError(RuntimeError):
    """Base exception for PhoneBox client and mapping errors."""


class PhoneBoxSecurityError(PhoneBoxError):
    """Raised when a URL, redirect, HTTP method, or endpoint violates security policy."""


class PhoneBoxUnavailableError(PhoneBoxError):
    """Raised when PhoneBox is unreachable, times out, or returns an HTTP error."""


class PhoneBoxPayloadError(PhoneBoxError):
    """Raised when PhoneBox returns malformed, oversized, or invalid telemetry data."""
