# MotoPilot
## Software Requirements Specification (SRS)

**Version:** 1.0  
**Date:** December 17, 2026  
**Status:** Initial Architecture Baseline  
**Product:** Autonomous Hybrid Multi-Agent Workstation

---

# 1. Introduction

## 1.1 Purpose

MotoPilot is a local-first, hybrid AI assistant designed to transform an Android smartphone and a Linux laptop into a unified autonomous multi-agent workstation.

The system uses the smartphone as a mobile AI interface and lightweight inference device, while the laptop provides the primary computational resources, agent orchestration and task execution capabilities.

The central objective is to create an AI system that understands the user's intentions, independently plans and delegates work to specialized worker agents, supervises their execution and continues interacting with them until the requested objective is completed.

The user should not need to manually coordinate agents or repeatedly provide instructions.

Human intervention should primarily be required for:
- Authorization and permission requests.
- Important decisions that require human judgment.
- Ambiguous requirements.
- Unrecoverable errors or blocked tasks.

This document establishes the functional, technical, architectural and operational requirements that will guide MotoPilot development.

## 1.2 Product Vision

MotoPilot aims to become a personal autonomous AI workstation capable of interacting with the user's digital environment through natural language and specialized agents.

The system follows three fundamental principles:

1. **User defines the objective:** The user communicates what they want to accomplish.
2. **Supervisor owns the objective:** The Supervisor Agent plans, delegates, evaluates and manages execution.
3. **Workers execute assigned responsibilities:** Specialized agents perform tasks and communicate with the Supervisor until completion.

The system must prioritize reliability, transparency, security and resource efficiency over unnecessary agent complexity.

## 1.3 Scope

MotoPilot will initially operate across two physical devices:

- Motorola Moto G9 Power running Android 11.
- HP laptop running Fedora Linux.

The initial release will provide:

- Local speech recognition.
- Local language-model inference.
- A persistent Supervisor Agent.
- Specialized laptop worker agents.
- Autonomous task delegation.
- Continuous supervisor-worker communication.
- Human-in-the-loop authorization.
- PhoneBox dashboard integration.
- USB-based device communication.
- Persistent task and conversation management.

## 1.4 Out of Scope for Initial Release

The following capabilities are explicitly excluded from the first release:

- Cloud-based agent orchestration.
- Multi-user collaboration.
- Distributed neural-network inference across devices.
- Autonomous financial transactions.
- Unrestricted shell execution.
- Automatic system administration without approval.
- Multi-device worker clusters.
- Complex self-modifying agents.
- Autonomous deployment to production environments.
- Always-listening voice activation.

These may be considered in future versions.

---

# 2. System Overview

## 2.1 Physical Architecture

### Device A: Moto G9 Power

Hardware:
- Processor: Qualcomm Snapdragon 662.
- RAM: Approximately 4 GB (to be verified).
- GPU: Adreno 610.
- OS: Android 11.
- Root access: Not required.

Responsibilities:

1. PhoneBox dashboard.
2. User interaction.
3. Audio capture.
4. Whisper speech recognition.
5. Optional lightweight local LLM.
6. Mobile AI client.
7. Device monitoring.
8. Communication with the laptop.

### Device B: HP Laptop

Hardware:
- Processor: AMD Ryzen 5 5500U.
- CPU: 6 cores / 12 threads.
- RAM: 16 GB.
- GPU: Integrated Radeon graphics.
- Storage: 512 GB SK hynix NVMe.
- OS: Fedora Linux.

Responsibilities:

1. Main Supervisor Agent.
2. Main LLM inference.
3. Task orchestration.
4. Worker management.
5. Desktop automation.
6. Coding assistance.
7. File operations.
8. System operations.
9. Conversation and task persistence.
10. Approval management.

## 2.2 Logical Architecture

The system consists of four layers.

### Layer 1: User Interface Layer

PhoneBox provides the primary mobile control panel.

Responsibilities:
- Accept voice and text input.
- Display assistant responses.
- Display agent and worker status.
- Display task progress.
- Show approval requests.
- Display completed results.
- Allow cancellation and interruption.

PhoneBox is an interface, not the primary agent orchestrator.

### Layer 2: Mobile Intelligence Layer

Runs inside Termux.

Components:
- Whisper inference engine.
- Optional lightweight Qwen model.
- Audio processing.
- Mobile agent client.
- Device monitoring.
- Communication service.

Responsibilities:
- Convert speech into text.
- Forward user intentions.
- Handle lightweight local requests.
- Receive supervisor responses.
- Present status to PhoneBox.

### Layer 3: Supervisor and Orchestration Layer

Runs on Fedora.

Components:
- Supervisor Agent.
- LLM inference service.
- Task planner.
- Task manager.
- Worker registry.
- Communication manager.
- Approval manager.
- Memory manager.

Responsibilities:
- Understand user objectives.
- Develop execution plans.
- Select workers.
- Delegate tasks.
- Evaluate worker results.
- Request additional work.
- Manage failures.
- Determine task completion.

### Layer 4: Worker Execution Layer

Runs on Fedora.

Initial worker categories:

1. Desktop Worker.
2. Coding Worker.
3. System Worker.
4. File Worker.
5. Research Worker.

Workers operate through standardized capabilities and return structured results.

---

# 3. Functional Requirements

## 3.1 User Interaction

**FR-001: Voice Input**

The system shall accept voice input from the Moto G9 Power microphone.

**FR-002: Text Input**

The system shall support text-based instructions through the MotoPilot interface.

**FR-003: Speech Recognition**

The system shall convert voice input into text using a locally running Whisper model.

**FR-004: Language Handling**

The system should support multilingual transcription, initially targeting English and Hindi.

**FR-005: Assistant Response**

The system shall display responses and task updates through PhoneBox.

**FR-006: Voice Output**

The system should support locally generated speech using a laptop-based TTS engine.

## 3.2 Supervisor Agent

**FR-007: Intent Understanding**

The Supervisor Agent shall interpret user requests and identify the intended objective.

**FR-008: Objective Creation**

The Supervisor shall create a persistent objective for every accepted task.

**FR-009: Task Decomposition**

The Supervisor shall decompose complex objectives into smaller executable tasks.

**FR-010: Worker Selection**

The Supervisor shall select suitable workers based on task requirements, available capabilities and resource availability.

**FR-011: Task Delegation**

The Supervisor shall assign tasks using a standardized communication protocol.

**FR-012: Continuous Supervision**

The Supervisor shall monitor assigned workers and receive their progress reports.

**FR-013: Result Evaluation**

The Supervisor shall evaluate worker outputs against the assigned objective and acceptance criteria.

**FR-014: Iterative Feedback**

If the result is incomplete, the Supervisor shall send additional instructions to the worker.

**FR-015: Worker Reassignment**

If a worker cannot complete a task, the Supervisor may reassign it to another suitable worker.

**FR-016: Completion Decision**

The Supervisor shall mark an objective completed only after evaluating the required completion criteria and evidence.

**FR-017: Human Escalation**

The Supervisor shall request human intervention when authorization, important judgment or clarification is required.

## 3.3 Worker Agents

**FR-018: Worker Registration**

The system shall maintain a registry of available workers and their capabilities.

**FR-019: Task Reception**

Workers shall receive standardized task assignments.

**FR-020: Task Execution**

Workers shall execute tasks within their assigned permissions.

**FR-021: Progress Reporting**

Workers shall report execution status and significant progress.

**FR-022: Result Reporting**

Workers shall return structured results and relevant evidence.

**FR-023: Clarification Requests**

Workers shall be able to request clarification from the Supervisor.

**FR-024: Failure Reporting**

Workers shall report errors and blocked states.

**FR-025: Execution Isolation**

Worker tasks shall maintain independent execution contexts and task identifiers.

## 3.4 Initial Worker Specifications

### Desktop Worker

Responsibilities:
- Take screenshots.
- Open and manage applications.
- Inspect active windows.
- Perform approved desktop operations.
- Return files and screenshots.

### Coding Worker

Responsibilities:
- Inspect repositories.
- Read and modify source code.
- Diagnose bugs.
- Implement requested features.
- Run tests.
- Report changed files and test results.

### System Worker

Responsibilities:
- Inspect system information.
- Monitor CPU and memory.
- Inspect running services.
- Read system logs.
- Execute approved system operations.

### File Worker

Responsibilities:
- Search files.
- Inspect documents.
- Organize files.
- Generate reports.
- Perform approved file operations.

### Research Worker

Responsibilities:
- Research technical subjects.
- Analyze documentation.
- Compare solutions.
- Return structured findings and references.

## 3.5 Human Authorization

**FR-026: Approval Management**

The system shall provide an approval mechanism for sensitive operations.

**FR-027: Approval Notification**

The system shall notify the user when an approval is required.

**FR-028: Approval Scope**

Approvals shall be restricted to the specific requested operation and its parameters.

**FR-029: Rejection Handling**

If an operation is rejected, the Supervisor shall revise the plan or terminate the affected task.

**FR-030: Manual Decision Requests**

The Supervisor shall request human input when important decisions cannot be safely or reliably resolved autonomously.

**FR-031: Cancellation**

The user shall be able to cancel an active objective.

## 3.6 Task and Memory Management

**FR-032: Conversation Persistence**

The system shall persist conversations locally.

**FR-033: Objective Persistence**

The system shall persist objectives independently of individual conversations.

**FR-034: Task History**

The system shall maintain task execution history.

**FR-035: Worker History**

The system shall record worker assignments, progress and results.

**FR-036: Recovery**

The system shall recover incomplete tasks after an application or system restart.

**FR-037: Context Management**

The Supervisor shall maintain relevant context across worker interactions.

**FR-038: Task Isolation**

Different objectives shall maintain independent task contexts.

---

# 4. Non-Functional Requirements

## 4.1 Performance

**NFR-001:** The system shall operate within the available RAM and CPU resources of both devices.

**NFR-002:** The mobile inference service shall avoid unnecessary concurrent model execution.

**NFR-003:** The laptop shall support at least one active Supervisor and multiple lightweight worker processes.

**NFR-004:** The system shall measure model latency, memory usage and CPU utilization.

**NFR-005:** Task execution shall be asynchronous where appropriate.

Initial performance targets will be established through benchmarking rather than assumed hardware capabilities.

## 4.2 Reliability

**NFR-006:** Temporary disconnection of the phone shall not corrupt laptop task state.

**NFR-007:** Worker failures shall be recorded and recoverable.

**NFR-008:** Repeated requests shall not cause duplicate destructive actions.

**NFR-009:** The system shall support task timeouts and bounded retry policies.

**NFR-010:** Task state shall be persisted before critical execution transitions.

## 4.3 Security

**NFR-011:** All services shall use authenticated communication.

**NFR-012:** The initial deployment shall restrict APIs to localhost and the trusted USB connection.

**NFR-013:** Workers shall use explicit capability permissions.

**NFR-014:** Arbitrary shell execution by the LLM shall be prohibited.

**NFR-015:** Destructive and privileged actions shall require authorization.

**NFR-016:** API credentials shall not be stored in source code.

**NFR-017:** Task execution and approval decisions shall be logged.

## 4.4 Maintainability

**NFR-018:** Mobile inference, orchestration and workers shall remain independently replaceable.

**NFR-019:** All inter-service communication shall follow documented schemas.

**NFR-020:** New workers shall be registerable without changing the PhoneBox interface.

**NFR-021:** Models shall be replaceable without redesigning the task protocol.

## 4.5 Offline Operation

**NFR-022:** Core voice recognition and local LLM inference shall operate without internet access after installation.

**NFR-023:** Local desktop and file operations shall not require external services.

**NFR-024:** External research and web-dependent capabilities may require internet connectivity.

---

# 5. Technical Architecture and Technology Stack

| Component | Selected technology |
|---|---|
| Mobile OS | Android 11 |
| Mobile environment | Termux |
| Mobile dashboard | PhoneBox |
| Speech recognition | whisper.cpp |
| Mobile LLM | Qwen 0.5B optional |
| Main LLM | Qwen 2.5 3B initially |
| Inference engine | llama.cpp |
| Backend | Python |
| API framework | FastAPI |
| Agent orchestration | Custom state machine initially |
| Advanced workflow framework | LangGraph, future |
| Communication | HTTP + WebSocket |
| Device communication | ADB forwarding |
| Database | SQLite |
| Future vector storage | Chroma |
| Desktop automation | KDE/Fedora-native tools |
| TTS | Piper |

Technology selections are initial baselines and may be changed only after a documented technical evaluation.

---

# 6. Communication Architecture

## 6.1 Communication Channels

The system shall use:

1. HTTP for task creation and service requests.
2. WebSocket for progress updates and live communication.
3. ADB forwarding for USB communication.
4. File transfer for screenshots, documents and audio.
5. Structured JSON messages for task communication.

## 6.2 Standard Message Types

- TASK_ASSIGN
- TASK_ACCEPTED
- TASK_PROGRESS
- TASK_RESULT
- TASK_FEEDBACK
- TASK_BLOCKED
- TASK_FAILED
- TASK_COMPLETED
- APPROVAL_REQUIRED
- APPROVAL_GRANTED
- APPROVAL_REJECTED
- TASK_CANCELLED

## 6.3 Standard Message Structure

Every message shall contain:

- message_id
- task_id
- conversation_id
- sender
- receiver
- message_type
- timestamp
- payload
- correlation_id

## 6.4 Task Lifecycle

A task shall follow the following lifecycle:

CREATED → PLANNED → ASSIGNED → ACCEPTED → RUNNING → REVIEWING

From REVIEWING, the task may transition to:

- COMPLETED
- RUNNING (additional work required)
- BLOCKED
- FAILED
- CANCELLED

An approval-required state shall pause the affected operation until authorization is received.

---

# 7. Supervisor-Worker Collaboration Model

## 7.1 Core Rule

The Supervisor owns the overall objective.

Workers own their assigned subtasks.

The user retains final authority over permissions and important decisions.

## 7.2 Execution Cycle

1. Receive user objective.
2. Interpret intent.
3. Create objective record.
4. Develop execution plan.
5. Select worker.
6. Assign task.
7. Receive worker progress.
8. Evaluate worker output.
9. Request further work if necessary.
10. Repeat until completion criteria are satisfied.
11. Notify user with final results.

## 7.3 Completion Verification

The Supervisor shall not accept a worker's claim of completion without appropriate evidence.

Examples:

- Coding task: changed files and test results.
- Screenshot task: generated screenshot artifact.
- File task: operation result and affected file list.
- System task: command output or service status.

## 7.4 Autonomous Execution Limits

The system shall support:
- Maximum iteration limits.
- Worker timeouts.
- Resource limits.
- Retry policies.
- Cancellation.
- Escalation to the user.

The Supervisor shall not continue indefinitely when a task cannot be completed.

---

# 8. Data Model

The initial SQLite database shall include the following entities.

## 8.1 Conversations

- conversation_id
- created_at
- updated_at
- title

## 8.2 Objectives

- objective_id
- conversation_id
- description
- status
- priority
- completion_criteria
- created_at
- updated_at

## 8.3 Tasks

- task_id
- objective_id
- parent_task_id
- assigned_worker
- description
- status
- retry_count
- created_at
- updated_at

## 8.4 Agent Messages

- message_id
- task_id
- sender
- receiver
- message_type
- payload
- timestamp

## 8.5 Approvals

- approval_id
- task_id
- requested_action
- parameters
- status
- decision_timestamp

## 8.6 Artifacts

- artifact_id
- task_id
- artifact_type
- storage_location
- checksum
- created_at

## 8.7 Worker Registry

- worker_id
- worker_name
- capabilities
- status
- permission_profile
- last_heartbeat

---

# 9. Initial API Requirements

## Mobile API

Base address through ADB forwarding:

http://127.0.0.1:8788

| Method | Endpoint | Description |
|---|---|---|
| GET | /health | Mobile service status |
| GET | /v1/device/status | Device metrics |
| POST | /v1/audio/transcribe | Speech recognition |
| GET | /v1/models | Available models |
| POST | /v1/assistant/input | Forward user input |

## Laptop API

Base address:

http://127.0.0.1:8000

| Method | Endpoint | Description |
|---|---|---|
| GET | /health | Orchestrator status |
| POST | /v1/objectives | Create objective |
| GET | /v1/objectives/{id} | Retrieve objective |
| POST | /v1/tasks | Create task |
| GET | /v1/tasks/{id} | Retrieve task |
| POST | /v1/approvals/{id}/decision | Submit approval |
| POST | /v1/objectives/{id}/cancel | Cancel objective |
| GET | /v1/workers | List workers |
| GET | /v1/system/status | System health |

These endpoints are initial API requirements. Detailed request and response schemas shall be maintained in API_CONTRACTS.md.

---

# 10. User Interface Requirements

The PhoneBox MotoPilot panel shall provide the following sections.

## 10.1 Assistant

- Voice input.
- Text input.
- Assistant responses.
- Conversation history.

## 10.2 Agents

- Supervisor status.
- Mobile agent status.
- Current objective.
- Current execution state.

## 10.3 Workers

- Worker list.
- Worker availability.
- Active assignments.
- Execution progress.

## 10.4 Activity

- Recent tasks.
- Completed tasks.
- Failed tasks.
- Worker messages.
- Notifications.

## 10.5 Approvals

- Pending requests.
- Action details.
- Approval and rejection.
- Decision history.

The interface shall remain usable even if an individual AI service is unavailable.

---

# 11. Installation and Deployment Requirements

## 11.1 Mobile Deployment

Installation sequence:

1. Factory reset or prepare Android.
2. Verify hardware and Android version.
3. Install PhoneBox.
4. Install Termux.
5. Install Termux:API.
6. Configure USB debugging.
7. Build llama.cpp.
8. Download and test a small Qwen model.
9. Build whisper.cpp.
10. Download and test Whisper Tiny.
11. Develop the mobile API.
12. Configure startup and background execution.

Root access shall not be required for the initial release.

## 11.2 Laptop Deployment

Installation sequence:

1. Prepare Fedora environment.
2. Verify storage and hardware.
3. Install build dependencies.
4. Build llama.cpp.
5. Download and test Qwen 2.5 3B.
6. Create Python virtual environment.
7. Develop Supervisor Agent.
8. Develop task manager and coordinator.
9. Implement worker registry.
10. Implement initial Desktop Worker.
11. Implement approval management.
12. Integrate PhoneBox desktop agent.
13. Configure systemd services.

## 11.3 Startup Requirements

The laptop orchestrator shall support systemd user services.

The mobile inference service shall support controlled Termux startup.

Automatic restart shall be implemented only after the individual services pass manual reliability tests.

---

# 12. Testing and Acceptance Criteria

## 12.1 Mobile AI Testing

- Qwen model loads successfully.
- Text prompts generate responses.
- Inference works without internet access.
- Memory consumption is measured.
- Device temperature is monitored.
- Whisper successfully transcribes English and Hindi test recordings.

## 12.2 Communication Testing

- USB communication is established.
- ADB forwarding works.
- Mobile health endpoint responds.
- Laptop receives mobile requests.
- Disconnection and reconnection are handled.

## 12.3 Supervisor Testing

- User objectives are interpreted.
- Complex requests are decomposed.
- Appropriate workers are selected.
- Workers receive correct instructions.
- Supervisor evaluates results.
- Incomplete work generates further instructions.
- Completed objectives are persisted.

## 12.4 Worker Testing

- Worker registration works.
- Worker accepts tasks.
- Worker reports progress.
- Worker returns evidence.
- Worker handles failures.
- Worker respects permission boundaries.

## 12.5 Human Authorization Testing

- Approval requests reach the user.
- Unapproved sensitive actions are blocked.
- Rejected operations are not executed.
- Approval decisions are persisted.

## 12.6 End-to-End Acceptance Test

**Scenario: Laptop screenshot**

User request:

"Take a screenshot of my laptop and show it to me."

Expected behavior:

1. Phone captures user input.
2. Whisper transcribes the request.
3. Mobile agent forwards the request.
4. Supervisor interprets the objective.
5. Supervisor assigns the task to Desktop Worker.
6. Desktop Worker captures the screenshot.
7. Worker returns the screenshot artifact.
8. Supervisor verifies the artifact.
9. Supervisor marks the objective completed.
10. PhoneBox displays the result.

**Acceptance condition:** The entire workflow completes without manual task forwarding or intervention, assuming all required permissions have already been granted.

---

# 13. Development Milestones

Development shall follow the sequence below. A milestone must satisfy its acceptance criteria before the next milestone begins.

## M0 — Hardware and Environment Verification

Deliverables:
- Verified phone hardware.
- Verified laptop hardware.
- Android environment prepared.
- Fedora environment prepared.
- USB debugging tested.

Exit criteria:
Both devices are ready for development.

## M1 — Mobile Model Validation

Deliverables:
- Termux installation.
- llama.cpp compilation.
- Qwen 0.5B GGUF inference.
- Whisper Tiny inference.
- Initial performance report.

Exit criteria:
Both models execute successfully on the phone.

## M2 — Laptop LLM and Supervisor

Deliverables:
- llama.cpp on Fedora.
- Qwen 3B inference.
- Supervisor prototype.
- Objective and task persistence.

Exit criteria:
Supervisor understands and manages a basic objective.

## M3 — Worker Framework

Deliverables:
- Worker registry.
- Task assignment protocol.
- Worker communication.
- Continuous feedback loop.
- Initial Desktop Worker.

Exit criteria:
Supervisor delegates and supervises a task until completion.

## M4 — Distributed Communication

Deliverables:
- Mobile API.
- Laptop API.
- USB communication.
- Task and result exchange.

Exit criteria:
Mobile agent can submit requests and receive completed results.

## M5 — PhoneBox Integration

Deliverables:
- MotoPilot dashboard.
- Live status.
- Task progress.
- Notifications.
- Approval interface.

Exit criteria:
The system can be operated through the phone.

## M6 — Reliability and Security

Deliverables:
- Recovery mechanisms.
- Permission policies.
- Task cancellation.
- Logging.
- Performance benchmarking.
- Security testing.

Exit criteria:
The complete system passes end-to-end acceptance tests.

---

# 14. Risks and Mitigation

| Risk | Mitigation |
|---|---|
| Mobile RAM limitations | Use small models and sequential inference |
| Android background process termination | Configure battery policies and service recovery |
| Slow local inference | Benchmark and move expensive workloads to laptop |
| Worker infinite loops | Iteration limits and task deadlines |
| Incorrect agent decisions | Result verification and approval policies |
| Device disconnection | Persistent task state and reconnection |
| Duplicate actions | Idempotency and execution records |
| Model hallucinations | Evidence-based verification |
| Unauthorized operations | Capability-based permissions |
| Storage limitations | External or separate model storage where necessary |

---

# 15. Future Enhancements

These features are not part of the initial implementation scope.

- Wake-word activation.
- Streaming voice interaction.
- Advanced multi-agent collaboration.
- Persistent semantic memory.
- Document RAG.
- Additional mobile AI models.
- Remote device access.
- Multiple worker machines.
- Advanced planning through LangGraph.
- Dynamic resource-aware model routing.
- Additional PhoneBox dashboard modules.

Each enhancement shall be evaluated against the existing architecture before implementation.

---

# 16. Project Governance and Development Rules

The following rules govern MotoPilot development.

1. This SRS is the primary architectural reference.
2. No new framework shall be introduced without a specific technical requirement.
3. Every component must have a defined responsibility.
4. Components must communicate through documented contracts.
5. No worker shall have unrestricted system permissions.
6. No milestone shall be skipped without documenting why.
7. Every major feature must have an acceptance test.
8. Performance optimizations must be based on actual measurements.
9. New features must not destabilize previously completed functionality.
10. Changes to architecture must be documented.
11. The first priority is a working end-to-end system, not a large collection of partially implemented agents.
12. A feature is not considered complete merely because its code has been written; it must pass its acceptance criteria.

---

# 17. Definition of Done — Initial Release

MotoPilot v1.0 will be considered functionally complete when:

- The Moto G9 Power can run local Whisper inference.
- The mobile device can communicate with Fedora over USB.
- The laptop can run a local LLM.
- The Supervisor can understand user objectives.
- The Supervisor can delegate work to specialized workers.
- Workers can communicate with the Supervisor repeatedly.
- The Supervisor can evaluate and verify results.
- Human approvals work correctly.
- Tasks and conversations survive application restarts.
- PhoneBox displays task progress and final results.
- The screenshot end-to-end acceptance scenario passes.
- The system operates without cloud AI APIs for its core local functionality.

---

# 18. Final Architectural Principle

MotoPilot is not intended to be a chatbot that occasionally calls tools.

It is intended to be a persistent autonomous personal assistant that manages objectives through specialized workers.

The user defines what needs to be accomplished.

The Supervisor decides how the objective should be achieved.

Workers perform the assigned operations and report their findings.

The Supervisor continuously evaluates and directs execution until the objective is completed or requires human intervention.

The user remains the final authority over permissions and important decisions.

**The system owns the workflow; the user owns the decisions.**
