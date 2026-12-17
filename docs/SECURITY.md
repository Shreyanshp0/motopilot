# MotoPilot Security Model

Security is a primary design constraint because MotoPilot operates on a real Fedora 45 workstation.

## 1. Permission Levels

| Level | Name | Description | Approval Policy |
| :--- | :--- | :--- | :--- |
| `0` | Read-only | Inspect logs, Bluetooth/network status, CPU/RAM/disk, running processes | Automatic |
| `1` | Pre-approved safe | Start configured dev servers, restart approved user apps, predefined diagnostics | Automatic only when explicitly allowlisted in `configs/permissions.yaml` |
| `2` | System modifications | Restart Bluetooth/NetworkManager, modify network or system settings | Explicit user approval required |
| `3` | High-risk operations | Delete pairing DBs, remove packages, modify firewall/critical config, privileged ops | Explicit approval + additional safeguards; destructive/unrestricted ops prohibited |

## 2. Mandatory Security Controls

1. **No arbitrary LLM shell execution**: The mobile LLM outputs structured intents and parameters; workers execute only predefined, allowlisted operations.
2. **Argument arrays only**: Subprocesses must be invoked with `argv` lists (`shell=False`), never shell-interpolated strings.
3. **Input validation**: All external payloads and worker parameters are validated strictly before planning or execution.
4. **Timeouts & output caps**: Every command has an explicit timeout and maximum captured stdout/stderr byte limit.
5. **Localhost binding & auth**: Services bind to `127.0.0.1` by default; mobile-to-laptop requests require authentication tokens.
6. **Task-specific expiring approvals**:
   - An `ApprovalToken` is bound to a specific `task_id`, `action_id`, and `operation_hash`.
   - Tokens expire after a configurable TTL (default: 300 seconds).
   - Tokens are single-use (`consumed` flag) to prevent replay attacks.
   - An approval for one operation cannot authorize a different operation.
7. **Duplicate & replay protection**: Requests carry a unique `request_id` checked against recent/stored IDs.
8. **No stored sudo passwords / no root shell**: Privileged operations (when introduced in later milestones) must use `polkit` or a narrowly scoped privileged helper.
9. **Fail-closed policy enforcement**: If a worker lookup, parameter validation, or policy check fails, MotoPilot never falls back to unrestricted command execution.
10. **Dry-run mode**: Supported in `PolicyEngine` and `BaseWorker.execute_action(..., dry_run=True)` to inspect proposed operations without side effects.
