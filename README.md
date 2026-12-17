# MotoPilot

**Local AI-Powered Linux Automation & Autonomous Desktop Operations Agent**

MotoPilot pairs a mobile AI inference node (Motorola Moto G9 Power running Termux, `whisper.cpp`, and `llama.cpp` with Qwen 2.5 0.5B Instruct) with a Fedora Linux 45 orchestration and execution agent.

## Core Principles

1. **Local-first**: No mandatory cloud APIs.
2. **Security-first**: The LLM never receives unrestricted shell access. All operations map to predefined, typed worker actions governed by a 4-tier permission model (`Level 0`–`Level 3`).
3. **Observable & Recoverable**: Every task follows an explicit state machine, writes structured audit records, enforces timeouts, and verifies outcomes.
4. **Hardware-aware**: Respects the Moto G9 Power's 3.6 GiB RAM and CPU-only inference limits, and Fedora's CPU/integrated-GPU environment.

## Project Structure

```text
motopilot/
├── mobile/          # Termux voice, Whisper, Qwen, and ADB bridge client
├── laptop/          # Fedora orchestration agent, workers, security, execution
├── integrations/    # ADB transport & PhoneBox integration adapters
├── configs/         # Permission policies & worker configuration
├── tests/           # Unit and integration tests
├── scripts/         # Setup, dev, and ADB forwarding helper scripts
└── docs/            # Architecture, API, security, installation, dev guides
```

## Current Status: Milestone 0 (Foundation)

- Project structure, packaging (`pyproject.toml`), and documentation
- YAML-backed configuration management (`configs/permissions.yaml`, `configs/workers.yaml`)
- Task state machine (`CREATED` → `VALIDATING` → `PLANNING` → `DIAGNOSING` → `AWAITING_APPROVAL` → `EXECUTING` → `VERIFYING` → `COMPLETED` + terminal/intervention states)
- 4-tier permission model (`Level 0`–`Level 3`), approval token abstractions, and policy engine with dry-run support
- Worker interface (`BaseWorker`) and `WorkerRegistry`
- Unit test suite runnable with `python3 -m unittest` (and `pytest` once dev dependencies are installed)

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for setup and test commands, and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the system design.
