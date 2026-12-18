# MotoPilot Security Model

## 1. Permission Levels

| Level | Name | Description | Approval Policy |
| :--- | :--- | :--- | :--- |
| `0` | `READ_ONLY` | Registered read-only diagnostic operations | Automatic |
| `1` | `SAFE_ALLOWLISTED` | Pre-approved safe operations | Automatic only if listed in `level_1_allowlist`; otherwise requires approval |
| `2` | `SYSTEM_MODIFICATION` | Service restarts, network/system modifications | Always requires explicit approval |
| `3` | `HIGH_RISK` | High-risk / privileged operations | Always requires explicit approval; destructive ops remain prohibited |

## 2. Enforced Protections

1. **Immutable Operation Registry**: Operations are registered at startup and frozen (`OperationRegistry.freeze()`). Unknown operations and invalid parameters are rejected.
2. **Trusted Command Building**: `argv` tuples are built exclusively by registered `command_builder` callables; `shell=True` is never used.
3. **Execution Authorization Separation**: `PolicyEngine.evaluate()` only checks policy eligibility. `CommandRunner.run()` requires an `ExecutionAuthorization` produced by `PolicyEngine.authorize_execution()`, which re-validates the registry, `worker_name`, `permission_level`, `argv`, and consumes any required approval token.
4. **Dry-Run Never Bypasses Authorization**: `dry_run=True` still requires valid `ExecutionAuthorization` and approval tokens when `requires_approval=True`.
5. **Atomic Single-Use Approvals**: `ApprovalRepository.validate_and_consume()` uses `BEGIN IMMEDIATE` and a single conditional `UPDATE ... WHERE consumed = 0 AND expires_at > ?` to prevent concurrent replay.
6. **Operation Hash Binding**: Approval tokens are bound to `(task_id, action_id, operation_hash)` using SHA-256.
7. **Network & API Safety**: Defaults to `127.0.0.1:8765` with `require_auth: true`. Non-loopback hosts are rejected by config validation if `require_auth: false`.
8. **Bounded Execution**: Process groups (`start_new_session=True`) are terminated with `SIGTERM` then `SIGKILL` on timeout or cancellation; stdout/stderr are capped at `max_output_bytes`.

## 3. Polkit Privilege Boundary (`laptop/security/privilege.py`)

Privileged operations (`bluetooth.service.start`, `bluetooth.service.restart`) use `pkexec` via a narrow `PrivilegePolicy` allowlist and are **disabled by default (`polkit_enabled=False`)** until a Fedora Polkit rule is explicitly installed and verified.

### Future Fedora Polkit Rule Installation / Removal (Manual)
- **Install**: Place a scoped `.rules` file in `/etc/polkit-1/rules.d/50-motopilot.rules` allowing only the specific `systemd` unit actions for the MotoPilot user.
- **Remove**: `sudo rm -f /etc/polkit-1/rules.d/50-motopilot.rules`

## 4. Current Security Limitations

- `polkit_enabled` is `False` by default; `bluetooth.service.start` and `bluetooth.service.restart` are blocked unless explicitly enabled.
- `MOTOPILOT_API_TOKEN` must be provided via environment or app factory for authenticated API requests.
- `MOTOPILOT_MOBILE_TOKEN` is loaded exclusively from the environment (never YAML/logs/API responses) for Android Mobile Worker `/capabilities` and `/device/status` (`X-MotoPilot-Token`). `mobile_worker` is read-only `GET` over loopback HTTP (`127.0.0.1:8787`), rejects redirects and non-loopback URLs, and `/ai/chat` is not integrated.
- Objectives (`ObjectiveService`) coordinate tasks only—they cannot execute commands, bypass `PolicyEngine`/`ApprovalRepository`, or auto-retry interrupted tasks on restart.
- Wi-Fi and VPN repair operations are not implemented.
