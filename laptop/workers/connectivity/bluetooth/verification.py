"""Post-repair verification comparing expected vs observed Bluetooth state."""

from __future__ import annotations

from collections.abc import Callable

from laptop.core.models import ActionResult, DiagnosticFinding, VerificationResult


def verify_post_repair(
    results: list[ActionResult],
    rerun_diagnostics: Callable[[], list[DiagnosticFinding]],
) -> VerificationResult:
    """Re-run diagnostics after repair and compare observed state against expected health."""
    if not results:
        return VerificationResult(verified=True, summary="No repair actions executed")

    post_findings = rerun_diagnostics()
    executed_ops = {r.operation_name for r in results}

    checks_failed: list[str] = []
    checks_passed: list[str] = []

    by_comp = {f.component: f for f in post_findings}

    if "bluetooth.radio.unblock" in executed_ops:
        rf = by_comp.get("bluetooth.rfkill")
        if rf and rf.status == "ok":
            checks_passed.append("rfkill unblocked")
        else:
            checks_failed.append("rfkill still blocked or unknown")

    if "bluetooth.service.start" in executed_ops or "bluetooth.service.restart" in executed_ops:
        svc = by_comp.get("bluetooth.service")
        if svc and svc.status == "ok":
            checks_passed.append("bluetooth.service active")
        else:
            checks_failed.append("bluetooth.service not active")

    if "bluetooth.devices.scan" in executed_ops:
        dev = by_comp.get("bluetooth.devices")
        if dev and dev.status == "ok":
            checks_passed.append("devices discovered")
        else:
            checks_failed.append("no devices discovered after scan")

    if not checks_failed and all(r.success for r in results):
        return VerificationResult(
            verified=True,
            summary=f"Post-repair verification succeeded ({', '.join(checks_passed)})",
            checks=tuple(post_findings),
        )

    if checks_passed and checks_failed:
        return VerificationResult(
            verified=False,
            summary=(
                f"Partial recovery: passed=[{', '.join(checks_passed)}], "
                f"failed=[{', '.join(checks_failed)}]"
            ),
            checks=tuple(post_findings),
        )

    return VerificationResult(
        verified=False,
        summary=f"Verification failed: {', '.join(checks_failed) or 'execution failed'}",
        checks=tuple(post_findings),
    )
