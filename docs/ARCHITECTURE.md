# MotoPilot Architecture

## 1. Distributed System Overview

MotoPilot splits responsibilities across two local nodes connected over USB/ADB:

1. **Mobile AI Node (Motorola Moto G9 Power — Android 11 / Termux)**
   - **Speech Recognition**: `whisper.cpp` (Whisper Tiny, ~77 MB, 16 kHz mono WAV).
   - **Intent Understanding**: `llama.cpp` HTTP server (Qwen 2.5 0.5B Instruct Q4_K_M, ~469 MB) on port `8080`.
   - **Resource Awareness**: Enforces configurable concurrency limits (e.g., max 1 LLM + 1 Whisper job) to stay within ~3.6 GiB total RAM.
   - **Role**: Captures voice, transcribes speech, converts natural language into structured task requests, submits tasks to the Fedora agent, and displays status/approval prompts. Never generates or executes raw shell commands.

2. **Fedora Execution & Orchestration Node (HP Laptop — Fedora 45 / KDE Plasma Wayland)**
   - **API Layer (`laptop/api/`)**: FastAPI + Pydantic v2 bound to `127.0.0.1:8765`, exposing REST endpoints and Server-Sent Events (SSE).
   - **Core Orchestrator (`laptop/core/`)**: Drives every task through a strict state machine, consults the `PolicyEngine`, manages expiring task-specific approvals, and coordinates workers.
   - **Worker System (`laptop/workers/`)**: Domain-specific modules (`bluetooth`, `network`, `system`, `development`, `services`, `desktop`) implementing `BaseWorker`.
   - **Controlled Execution (`laptop/execution/`)**: Subprocess runner using argument arrays (`shell=False`), timeouts, output size caps, and process cleanup.
   - **Storage (`laptop/storage/`)**: SQLite persistence for tasks, state transitions, approval tokens, and audit logs.

## 2. Communication Topology

```text
+-----------------------------------+          USB / ADB          +-----------------------------------+
| Mobile Node (Moto G9 Power)       |                             | Fedora 45 Workstation             |
|                                   |  adb forward 8080 -> 8080   |                                   |
| - whisper.cpp (Tiny)              | <-------------------------- | - FastAPI Agent (127.0.0.1:8765)  |
| - llama.cpp (Qwen 2.5 0.5B :8080) |  adb reverse 8765 -> 8765   | - Orchestrator & PolicyEngine     |
| - Mobile Bridge Client            | --------------------------> | - Workers (Bluetooth, etc.)       |
+-----------------------------------+                             +-----------------------------------+
                                                                                   ^
                                                                                   | Local HTTP/SSE
                                                                                   v
                                                                  +-----------------------------------+
                                                                  | PhoneBox Integration Adapter      |
                                                                  +-----------------------------------+
```

## 3. Task State Machine

Every task follows a deterministic lifecycle:

```text
CREATED -> VALIDATING -> PLANNING -> DIAGNOSING -> AWAITING_APPROVAL -> EXECUTING -> VERIFYING -> COMPLETED
```

Terminal and intervention states:
- `FAILED`: Unrecoverable error or verification failure.
- `CANCELLED`: Cancelled by user or timeout before completion.
- `REQUIRES_MANUAL_INTERVENTION`: Issue diagnosed that cannot be safely automated or requires physical/manual action.

Read-only (`Level 0`) and explicitly allowlisted safe (`Level 1`) operations may transition directly from `DIAGNOSING` to `EXECUTING` (or `COMPLETED` if diagnostic-only) without entering `AWAITING_APPROVAL`.

## 4. Worker Interface

Every worker inherits from `BaseWorker` (`laptop/workers/base.py`) and implements:
- `supported_intents()` -> list of supported task intents
- `validate_parameters(intent, parameters)` -> validated parameters or error
- `diagnose(task)` -> structured diagnostic findings
- `propose_actions(task, diagnosis)` -> typed `ProposedAction` list with permission levels
- `execute_action(action, dry_run=False)` -> structured `ActionResult`
- `verify(task, action_results)` -> structured `VerificationResult`
