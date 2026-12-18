"""Exceptions for the Android Mobile Worker integration."""

from __future__ import annotations


class MobileWorkerError(RuntimeError):
    """Base exception for Android Mobile Worker client errors."""


class MobileWorkerSecurityError(MobileWorkerError):
    """Raised when URL, redirect, HTTP method, or endpoint violates security policy."""


class MobileWorkerAuthError(MobileWorkerError):
    """Raised when the mobile worker token is missing or rejected (HTTP 401/403)."""


class MobileWorkerUnavailableError(MobileWorkerError):
    """Raised when the mobile worker is unreachable, times out, or returns HTTP errors."""


class MobileWorkerPayloadError(MobileWorkerError):
    """Raised when the mobile worker returns malformed, oversized, or invalid payloads."""
