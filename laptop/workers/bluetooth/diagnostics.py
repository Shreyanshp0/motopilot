"""Output parsers and fault classification for Bluetooth diagnostics."""

from __future__ import annotations

from laptop.core.models import ActionResult, DiagnosticFinding


def classify_service_status(result: ActionResult) -> DiagnosticFinding:
    """Classify systemd bluetooth.service status."""
    text = f"{result.stdout}\n{result.stderr}".lower()
    if "active: active (running)" in text:
        return DiagnosticFinding(
            component="bluetooth.service",
            status="ok",
            summary="Bluetooth systemd service is active and running",
            details={"classification": "healthy", "exit_code": result.exit_code},
        )
    if "active: failed" in text or "failed with result" in text:
        return DiagnosticFinding(
            component="bluetooth.service",
            status="error",
            summary="Bluetooth daemon failed",
            details={"classification": "daemon_failure", "exit_code": result.exit_code},
        )
    if "active: inactive" in text or "dead" in text or result.exit_code == 3:
        return DiagnosticFinding(
            component="bluetooth.service",
            status="error",
            summary="Bluetooth systemd service is stopped",
            details={"classification": "service_stopped", "exit_code": result.exit_code},
        )
    return DiagnosticFinding(
        component="bluetooth.service",
        status="unknown",
        summary="Unable to determine Bluetooth service state",
        details={"classification": "unknown", "error": result.error},
    )


def classify_rfkill_status(result: ActionResult) -> DiagnosticFinding:
    """Classify rfkill radio block state."""
    text = f"{result.stdout}\n{result.stderr}".lower()
    soft_blocked = "soft blocked: yes" in text
    hard_blocked = "hard blocked: yes" in text
    if soft_blocked or hard_blocked:
        return DiagnosticFinding(
            component="bluetooth.rfkill",
            status="error",
            summary="Bluetooth radio is blocked by rfkill",
            details={
                "classification": "radio_blocked",
                "soft_blocked": soft_blocked,
                "hard_blocked": hard_blocked,
            },
        )
    if "soft blocked: no" in text and "hard blocked: no" in text:
        return DiagnosticFinding(
            component="bluetooth.rfkill",
            status="ok",
            summary="Bluetooth radio is unblocked",
            details={"classification": "healthy", "soft_blocked": False, "hard_blocked": False},
        )
    return DiagnosticFinding(
        component="bluetooth.rfkill",
        status="unknown",
        summary="No Bluetooth rfkill entry found or state unknown",
        details={"classification": "unknown", "error": result.error},
    )


def classify_controller_status(result: ActionResult) -> DiagnosticFinding:
    """Classify bluetoothctl controller availability and power state."""
    text = f"{result.stdout}\n{result.stderr}".lower()
    if "no default controller available" in text or (
        not result.success and "controller" not in text
    ):
        return DiagnosticFinding(
            component="bluetooth.controller",
            status="error",
            summary="Bluetooth adapter/controller unavailable",
            details={"classification": "adapter_unavailable", "error": result.error},
        )
    if "powered: no" in text:
        return DiagnosticFinding(
            component="bluetooth.controller",
            status="warning",
            summary="Bluetooth controller is present but powered off",
            details={"classification": "adapter_powered_off"},
        )
    if "powered: yes" in text:
        return DiagnosticFinding(
            component="bluetooth.controller",
            status="ok",
            summary="Bluetooth controller is available and powered on",
            details={"classification": "healthy"},
        )
    return DiagnosticFinding(
        component="bluetooth.controller",
        status="unknown",
        summary="Bluetooth controller state is unknown",
        details={"classification": "unknown", "error": result.error},
    )


def classify_devices_list(result: ActionResult) -> DiagnosticFinding:
    """Classify known/paired Bluetooth devices from bluetoothctl devices."""
    lines = [ln.strip() for ln in result.stdout.splitlines() if ln.strip().startswith("Device ")]
    if not result.success and not lines:
        return DiagnosticFinding(
            component="bluetooth.devices",
            status="error",
            summary="Bluetooth devices unavailable",
            details={"classification": "device_unavailable", "error": result.error},
        )
    if not lines:
        return DiagnosticFinding(
            component="bluetooth.devices",
            status="warning",
            summary="No known Bluetooth devices found",
            details={"classification": "device_unavailable", "device_count": 0},
        )
    return DiagnosticFinding(
        component="bluetooth.devices",
        status="ok",
        summary=f"Found {len(lines)} known Bluetooth device(s)",
        details={"classification": "healthy", "device_count": len(lines), "devices": lines},
    )
