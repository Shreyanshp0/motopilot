"""Exceptions for the model-independent Supervisor Agent."""

from __future__ import annotations


class SupervisorError(ValueError):
    """Base error for supervisor planning and validation."""


class PlanNotFoundError(SupervisorError):
    """Raised when an execution plan does not exist."""


class PlanningError(SupervisorError):
    """Raised when an objective cannot be confidently mapped to supported capabilities."""


class PlanValidationError(SupervisorError):
    """Raised when a plan fails capability, parameter, or dependency validation."""
