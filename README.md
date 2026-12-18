# MotoPilot

**Local AI-Powered Linux Automation & Autonomous Desktop Operations Agent**

MotoPilot pairs a mobile AI inference node (Motorola Moto G9 Power running Termux, `whisper.cpp`, and `llama.cpp` with Qwen 2.5 0.5B Instruct) with a Fedora Linux 45 orchestration and execution agent.

## Core Principles

1. **Local-first**: No mandatory cloud APIs.
2. **Security-first**: The LLM is an untrusted planner and never receives unrestricted shell access. All operations map to immutable, registered operations in `OperationRegistry` and pass through `PolicyEngine.authorize_execution` before `CommandRunner`.
3. **Observable & Recoverable**: Every task follows an explicit state machine, persists state/diagnostics/approvals/audit events in SQLite (WAL mode, foreign keys enabled), enforces timeouts and process-group termination, and verifies outcomes.
4. **Hardware-aware**: Respects the Moto G9 Power's 3.6 GiB RAM and CPU-only inference limits, and Fedora's CPU/integrated-GPU environment.

## Implemented Components (`foundation/harden-execution-core`)

- **Operation Registry** (`laptop/core/operation_registry.py`, `operation_models.py`): Immutable predefined operations with strict `ParameterSpec` validation and trusted command builders.
- **Secure Execution Engine** (`laptop/execution/`): `CommandRunner` (`shell=False`, argument arrays only), `ProcessManager` (process-group `SIGTERM` -> `SIGKILL`), `BoundedStreamBuffer` (bounded stdout/stderr capture), and `ExecutionAuthorization` boundary.
- **SQLite Persistence** (`laptop/storage/`): Schema migrations (`001_initial.sql`), `TaskRepository`, `ApprovalRepository` (atomic single-use token consumption), and `AuditRepository`.
- **Security & Config Hardening** (`laptop/core/policy_engine.py`, `laptop/core/config.py`, `laptop/security/permissions.py`): Fail-closed authorization, dry-run never bypasses authorization, strict YAML type/range validation.
- **Task Orchestrator** (`laptop/core/orchestrator.py`, `task_service.py`, `execution_service.py`): Full lifecycle orchestration, deduplication, approval gating, cancellation, and SSE event publishing.
- **FastAPI Application** (`laptop/api/`): Modular routes (`/health`, `/workers`, `/tasks`, `/approvals`), Bearer auth + payload size middleware, Pydantic v2 schemas. *(Requires `fastapi` and `pydantic` installed to run.)*
- **Connectivity Worker** (`laptop/workers/connectivity/`): `ConnectivityWorker` with read-only Bluetooth diagnostics, controlled unprivileged repair (`unblock_bluetooth_radio`, `scan_bluetooth_devices`) + post-repair verification, Polkit-gated service actions (disabled by default), and Wi-Fi/VPN interface stubs.
- **Android Mobile Worker Integration** (`laptop/integrations/mobile_worker/`): Read-only HTTPX client over ADB forwarding (`adb forward tcp:8787 tcp:8787`) and `/mobile/{health,capabilities,device/status}` endpoints using `MOTOPILOT_MOBILE_TOKEN`.
- **Objective Management (M2)** (`laptop/core/objective_service.py`, `laptop/storage/objective_repository.py`, `laptop/api/routes/objectives.py`): Persistent user-defined goals coordinating multiple tasks across restarts with deterministic progress tracking.

See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for test commands and [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the execution pipeline.
