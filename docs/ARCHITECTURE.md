# MotoPilot Architecture

## 1. Execution & Trust Pipeline

The mobile LLM is an untrusted planner. Every OS operation follows a strict, fail-closed pipeline on the Fedora host:

```text
User / Mobile Request
        |
        v
FastAPI + AuthAndSizeMiddleware (Bearer auth, 64 KiB cap)
        |
        v
Orchestrator (TaskService deduplication + State Machine)
        |
        v
Worker (e.g. BluetoothWorker) -> ProposedAction
        |
        v
OperationRegistry (immutable operation + ParameterSpec + trusted argv)
        |
        v
PolicyEngine.authorize_execution (Level 0-3 + ApprovalRepository atomic consume)
        |
        v
ExecutionAuthorization -> CommandRunner (shell=False, process group, bounded output)
        |
        v
ActionResult + AuditRepository -> Worker.verify() -> COMPLETED / MANUAL_INTERVENTION
```

## 2. Database Schema (`laptop/storage/migrations/001_initial.sql`)

SQLite is configured with `PRAGMA foreign_keys = ON`, `PRAGMA journal_mode = WAL`, and `PRAGMA busy_timeout = 5000`:
- `tasks`: Task metadata, `request_id` (UNIQUE), state, approval status, verification JSON, UTC timestamps.
- `task_state_history`: Append-only state transition log (`task_id` FK).
- `diagnostic_findings`: Structured worker findings (`task_id` FK).
- `proposed_actions`: Actions proposed by workers with `operation_hash` (`task_id` FK).
- `action_results`: Exit codes, bounded stdout/stderr, duration, dry-run flag (`task_id` FK).
- `approvals`: Expiring single-use tokens bound to `(task_id, action_id, operation_hash)`.
- `audit_events`: Immutable security and execution audit trail.
- `objectives` & `objective_tasks` (`002_objectives.sql`): Persistent user-defined goals (`pending`, `active`, `paused`, `completed`, `failed`, `cancelled`) and ordered links to existing `tasks` (`PRIMARY KEY (objective_id, task_id)`).
- `execution_plans` & `execution_plan_steps` (`003_execution_plans.sql`): Persistent `ExecutionPlan` versions (`UNIQUE (objective_id, version)`) and ordered `PlanStep`s (`UNIQUE (plan_id, step_order)`).
- `schema_migrations`: Tracks applied `.sql` migration files.

## 3. Task & Objective State Machines

```text
CREATED -> VALIDATING -> PLANNING -> DIAGNOSING -> AWAITING_APPROVAL -> EXECUTING -> VERIFYING -> COMPLETED
```

Terminal states: `COMPLETED`, `FAILED`, `CANCELLED`, `REQUIRES_MANUAL_INTERVENTION`.

Objectives (`laptop/core/objective_service.py`) coordinate multiple tasks across restarts without executing commands directly:

```text
pending -> active <-> paused -> completed | failed | cancelled
```

Progress (`0–100`) is computed deterministically from linked task states (`COMPLETED=100`, `VERIFYING=85`, `EXECUTING=60`, `AWAITING_APPROVAL=45`, `DIAGNOSING=30`, `PLANNING=20`, `VALIDATING=10`, `CREATED/FAILED/CANCELLED=0`). On restart, paused/active objectives and task links are restored from SQLite without re-running interrupted tasks.

## 3.1 Model-Independent Supervisor (`laptop/supervisor/`)

- `CapabilityResolver`: Reads available `WorkerCapability` metadata from `WorkerRegistry` and validates step parameters via each worker's `validate_parameters()`.
- `BasePlanner` / `DeterministicPlanner`: Maps objectives to structured `ExecutionPlan`s (replaceable by an LLM planner in M3.2).
- `SupervisorService`: Coordinates objective lookup, capability discovery, topological dependency validation (rejecting self/missing/duplicate/cyclic dependencies), and `PlanRepository` persistence—never executing commands or bypassing `PolicyEngine`.

## 4. Modular Worker Architecture (`laptop/workers/`)

- `base.py`: `BaseWorker` contract (`worker_id`, `capabilities()`, `can_handle()`, `diagnose()`, `plan()`, `execute_action()`, `verify()`, `rollback()`) and `WorkerCapability` metadata.
- `registry.py`: `WorkerRegistry(operation_registry=...)` performs deterministic registration, duplicate/intent-conflict rejection, platform compatibility checks, binary dependency checks (`shutil.which`), and **operation registration validation**.
  - When `operation_registry` is supplied (always true in `build_container()`), `WorkerRegistry.register()` enforces `set(worker.declared_operations()) == {op.operation_id for op in operation_registry.list_operations(worker=worker.worker_id)}` before inserting the worker or its intents. Any missing, unexpected, or cross-worker operation raises `WorkerError` and fails startup cleanly.
  - Standalone `WorkerRegistry()` without an `operation_registry` skips operation validation for isolated unit tests.
- `connectivity/`: First subsystem worker (`ConnectivityWorker`):
  - **Implemented**: Bluetooth diagnostics (`diagnose_bluetooth`, `check_bluetooth_status`, `list_bluetooth_devices`, `check_bluetooth_service`) and controlled Bluetooth repairs (`repair_bluetooth`, `unblock_bluetooth_radio`, `scan_bluetooth_devices`, plus Polkit-gated `start_bluetooth_service` / `restart_bluetooth_service`).
  - **Interfaces only (planned)**: `connectivity/wifi/` (`WiFiInterface`) and `connectivity/vpn/` (`VPNInterface`).
- `system/`: `SystemWorker` (`worker_id="system"`, disabled by default in `configs/workers.yaml` via `workers.system.enabled: false`):
  - **Implemented (READ_ONLY)**: `get_system_info`, `check_cpu_usage` (bounded `sample_interval_ms` 100–1000 ms via `/proc/stat`, `/proc/cpuinfo`, `os.getloadavg()`), `check_memory_usage` (`/proc/meminfo` preferring `MemAvailable`), `check_system_uptime` (`/proc/uptime`), `check_os_info` (`/etc/os-release`, `os.uname()`).
  - **Native Diagnostic Execution (`NativeRunner`)**: Registered `READ_ONLY` `OperationDefinition`s with `native_handler` run through `PolicyEngine.authorize_execution()` and `ExecutionService.execute()` inside isolated `multiprocessing.get_context("spawn")` child processes (threads cannot be forcibly terminated on timeout). Each child runs in its own session (`os.setsid()`), resolves handlers only from a server-configured trusted bootstrap registry, enforces `execution.max_concurrent_native` (default `4`), verifies termination (`SIGTERM` -> `SIGKILL` + `join`) on timeout/cancellation, encodes bounded valid JSON (`encode_bounded_json`, never exceeding `max_output_bytes`), and records exactly one terminal audit event (`execution.completed`, `execution.failed`, `execution.timed_out`, or `execution.cancelled`).
  - **Partial Failure**: `get_system_info` reports per-subsystem `DiagnosticFinding`s and preserves successful findings if one collector fails.
  - **PhoneBox Telemetry**: When `integrations.phonebox.enabled: true` in `configs/workers.yaml`, `SystemWorker` consumes fresh `/api/state` snapshots via `PhoneBoxClient` (loopback-only `GET`) for CPU, memory, and uptime, and falls back to `NativeRunner` `/proc` collectors when PhoneBox is unavailable or stale. See [PHONEBOX_INTEGRATION.md](PHONEBOX_INTEGRATION.md).
  - **Android Mobile Worker (`laptop/integrations/mobile_worker/`)**: Read-only async HTTPX client (`MobileWorkerClient`) connecting over ADB forwarding (`adb forward tcp:8787 tcp:8787`) to `http://127.0.0.1:8787` (`/health`, `/capabilities`, `/device/status`), wired into `AppContainer` and `/mobile/*` routes. Not registered as an executable `BaseWorker` in this milestone.

### Adding a New Worker (Minimal Example)

1. Register operations in `OperationRegistry` (`PermissionLevel`, `ParameterSpec`, trusted `command_builder`).
2. Subclass `BaseWorker` with `worker_id`, `supported_intents()`, `required_binaries()`, `diagnose()`, `propose_actions()`, and `verify()` (calling `ExecutionService.execute()`—never `subprocess` directly).
3. Register the worker in `laptop/api/dependencies.py`.
