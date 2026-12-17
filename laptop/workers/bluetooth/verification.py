"""Verification helpers for Bluetooth worker."""

from __future__ import annotations

from laptop.core.models import ActionResult, DiagnosticFinding, VerificationResult


def verify_bluetooth_diagnostics(
    findings: list[DiagnosticFinding], results: list[ActionResult]
) -> VerificationResult:
    """Summarize diagnostic/action verification."""
    errors = [f for f in findings if f.status == "error"]
    if errors:
        return VerificationResult(
            verified=False,
            summary=f"Bluetooth diagnostics detected {len(errors)} issue(s)",
            checks=tuple(findings),
        )
    return VerificationResult(
        verified=all(r.success for r in results) if results else True,
        summary="Bluetooth diagnostics completed with no critical errors",
        checks=tuple(findings),
    )
