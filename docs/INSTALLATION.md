# Installation Guide

## Prerequisites (Fedora 45 Workstation)

- Python 3.11+ (tested on Python 3.15.2)
- `adb` (Android SDK Platform Tools, available at `/home/shreyanshp0/Android/Sdk/platform-tools/adb`)
- System diagnostic tools: `systemctl`, `rfkill`, `bluetoothctl`, `journalctl`, `lsusb`

## Python Environment Setup

Create a virtual environment and install MotoPilot in editable mode with dev tools:

```bash
cd /home/shreyanshp0/Projects/motopilot
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Missing Dependencies in Base System Python

As of Milestone 0, the following packages from `pyproject.toml` are not pre-installed in the system Python and will be needed for Milestone 1+ (and `pytest` for dev):

- `fastapi`
- `pydantic>=2.7.0`
- `uvicorn[standard]`
- `pytest`, `pytest-asyncio`, `ruff`, `mypy` (dev)

Install them inside `.venv` via `pip install -e ".[dev]"` (or via Fedora `dnf` if preferred for system packages).

## ADB Port Forwarding (Verified in Milestone 4)

```bash
# Laptop -> Phone (Qwen llama.cpp server)
adb forward tcp:8080 tcp:8080

# Phone -> Laptop (Fedora MotoPilot agent)
adb reverse tcp:8765 tcp:8765
```
