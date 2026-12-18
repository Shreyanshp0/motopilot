# MotoPilot API Contracts

Implemented in `laptop/api/` (requires `fastapi` and `pydantic` installed).

## Authentication & Limits
- All endpoints except `GET /health` require `Authorization: Bearer <MOTOPILOT_API_TOKEN>` when `server.require_auth: true`.
- Request bodies are capped at 64 KiB (`413` on overflow).

## Endpoints

- `GET /health` — Returns service status, registered workers count, and registered operations count.
- `GET /workers` — Lists registered workers with `worker_id`, `supported_intents`, `operation_ids`, `required_permissions`, `supported_platforms`, `required_binaries`, `available`, and `unavailable_reason`.
- `POST /tasks` — Submit a `TaskCreateRequest` (deduplicated by `request_id`; `201` on create, `200` on duplicate).
- `GET /tasks/{task_id}` — Retrieve task status, diagnostics, proposed actions, and action results.
- `POST /tasks/{task_id}/cancel` — Cancel an active task and terminate running process groups.
- `GET /tasks/{task_id}/events` — Stream task state transitions via Server-Sent Events (`text/event-stream`).
- `GET /tasks/{task_id}/approvals` — List approval tokens associated with a task.
- `POST /approvals/{token_id}/decision` — Submit `{ "approved": bool, "decided_by": "..." }` to approve or reject a pending token and resume/cancel the task.
- `GET /mobile/health` — Check Android Mobile Worker reachability (`503` if disabled or disconnected).
- `GET /mobile/capabilities` — Retrieve Android Mobile Worker capabilities (`X-MotoPilot-Token` via `MOTOPILOT_MOBILE_TOKEN`).
- `GET /mobile/device/status` — Retrieve Android model, Android version, memory/swap, storage, and battery status.
- `POST /objectives` / `GET /objectives` / `GET /objectives/{objective_id}` / `PATCH /objectives/{objective_id}` — Create, list, inspect, and update persistent objectives.
- `POST /objectives/{objective_id}/{start,pause,resume,cancel}` — Manage objective lifecycle transitions.
- `GET /objectives/{objective_id}/tasks` / `POST /objectives/{objective_id}/tasks/{task_id}` / `DELETE /objectives/{objective_id}/tasks/{task_id}` — List, attach, and detach tasks.
- `POST /objectives/{objective_id}/plans` / `GET /objectives/{objective_id}/plans` — Generate and list `ExecutionPlan`s for an objective.
- `GET /plans/{plan_id}` / `POST /plans/{plan_id}/validate` — Retrieve and validate an `ExecutionPlan`.
