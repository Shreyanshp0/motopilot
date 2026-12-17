# PhoneBox Integration

MotoPilot consumes telemetry from an existing local **PhoneBox Agent** (`https://github.com/ersinkoc/phonebox`) without modifying PhoneBox or adding new PhoneBox endpoints.

## Reused Endpoints (Read-Only `GET` Only)

| Endpoint | Purpose | Client Method |
| :--- | :--- | :--- |
| `GET /api/state` | System snapshot under `pc` (`cpu`, `cpuName`, `cpuTemp`, `cpuPower`, `ramUsedGb`, `ramTotalGb`, `swapUsedGb`, `swapTotalGb`, `uptimeSec`, `netDownBps`, `netUpBps`, `gpu`, `gpus[]`, `disks[]`) | `PhoneBoxClient.get_state()` / `get_telemetry_snapshot()` |
| `GET /api/procs?top={limit}` | Bounded process group list (`total`, `groups[]`, `1 <= limit <= 200`) | `PhoneBoxClient.get_processes(limit)` |
| `GET /api/procs/detail?name={name}` | Process details for a group (no CLI args logged) | `PhoneBoxClient.get_process_detail(name)` |

Forbidden endpoints (`/api/procs/kill`, `/api/apps/open`, `/api/run/*`) and all non-`GET` methods are rejected by `PhoneBoxClient`.

## Security & Configuration (`configs/workers.yaml`)

```yaml
integrations:
  phonebox:
    enabled: true
    base_url: "http://127.0.0.1:8765"
    timeout_seconds: 3
    snapshot_max_age_seconds: 5
    max_response_bytes: 1048576
```

- **Loopback-only**: `validate_loopback_url()` rejects public IPs, private LAN IPs, Tailscale IPs, arbitrary hostnames, and embedded credentials.
- **No redirects**: `follow_redirects=False` and any `3xx` response raises `PhoneBoxSecurityError`.
- **Bounded responses**: Responses exceeding `max_response_bytes` raise `PhoneBoxPayloadError`.

## Data Freshness & Conversions

- Binary GiB conversion: `1 GiB = 1024^3 = 1,073,741,824 bytes` (`GIB_TO_BYTES`).
- Missing/null sensor values remain `None` (never coerced to `0`).
- `FreshnessStatus`: `fresh`, `stale` (`age > snapshot_max_age_seconds`, missing timestamp, or future timestamp > 5s skew), `partial` (missing core fields), or `unavailable` (missing `pc`).
- Every diagnostic finding includes `source` (`phonebox` or `local`), `freshness`, `timestamp`, `available_metrics`, and `missing_metrics`.
- When PhoneBox is unavailable or stale, `SystemWorker` falls back to MotoPilot's isolated `NativeRunner` (`/proc` collectors). `system.resources.os_info` always runs locally.

## Live Host Verification

On a host with PhoneBox Agent listening on `127.0.0.1:8765`:

```bash
curl -s http://127.0.0.1:8765/api/state | python3 -m json.tool | head -n 30
curl -s "http://127.0.0.1:8765/api/procs?top=10" | python3 -m json.tool | head -n 30
MOTOPILOT_TEST_LIVE_PHONEBOX=1 .venv/bin/pytest tests/test_phonebox_live.py -v
```

## Future SSE Integration

PhoneBox exposes `GET /api/stream` (SSE emitting `state`, `event`, and `work` events; not WebSockets). MotoPilot currently polls `/api/state` on-demand per diagnostic task and can add an SSE consumer in `PhoneBoxClient` in a future milestone without changing `TelemetrySnapshot` or `mapper.py`.
