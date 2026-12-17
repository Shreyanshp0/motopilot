# Development Guide

## Running Milestone 0 Tests

Milestone 0 tests use Python's built-in `unittest` module (and are also `pytest`-compatible), so they run with zero external test runner dependencies:

```bash
cd /home/shreyanshp0/Projects/motopilot
python3 -m unittest discover -s tests -v
```

Once `pytest` is installed in `.venv`:

```bash
pytest -v
```

## Code Quality Checks (once dev tools are installed)

```bash
ruff check laptop mobile integrations tests
mypy laptop mobile integrations
```

## Milestone Roadmap

- **Milestone 0 (Current)**: Foundation — structure, configs, state machine, permission/policy engine, worker interface, docs, unit tests.
- **Milestone 1**: Fedora Agent — FastAPI app, SQLite persistence, worker registry, read-only command runner, health endpoint.
- **Milestone 2**: Bluetooth Diagnostics — read-only diagnostics, fault classification, mocked tests.
- **Milestone 3**: Controlled Repairs — approval workflow, predefined repairs, verification, cancellation.
- **Milestone 4**: Mobile AI Integration — Whisper + Qwen + ADB bridge.
- **Milestone 5**: PhoneBox Integration — inspect PhoneBox and connect API/UI.
- **Milestone 6**: Additional Workers — network, dev server, Docker, system, desktop.
