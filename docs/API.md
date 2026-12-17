# MotoPilot API Contracts (v1)

Base URL (default): `http://127.0.0.1:8765/api/v1`

> Note: FastAPI endpoints will be implemented in **Milestone 1**. This document defines the v1 contract.

## Endpoints

### `POST /api/v1/tasks`
Submit a new task from the mobile node, CLI, or PhoneBox.

Request body:
```json
{
  "request_id": "unique-request-id",
  "source": "mobile_voice",
  "transcript": "Fix my Bluetooth",
  "intent": "repair_bluetooth",
  "parameters": {},
  "requested_autonomy": "diagnose_and_repair"
}
```

### `GET /api/v1/tasks/{task_id}`
Return task status, current state, stage, and progress.

### `GET /api/v1/tasks/{task_id}/result`
Return diagnosis, executed actions, and verification results.

### `POST /api/v1/tasks/{task_id}/approval`
Approve or reject a specific proposed operation using its `approval_token_id` and `operation_hash`.

### `POST /api/v1/tasks/{task_id}/cancel`
Request cancellation of an active task.

### `GET /api/v1/events`
Server-Sent Events (SSE) stream of live task state transitions and logs.

### `GET /api/v1/system/health`
Return Fedora agent health, version, and worker readiness.

### `GET /api/v1/workers`
Return registered workers, supported intents, and permission levels.
