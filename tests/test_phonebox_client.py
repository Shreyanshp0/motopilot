"""Tests for PhoneBox telemetry client, mapper, security, and SystemWorker integration."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

from laptop.core.config import ConfigError, PermissionsConfig, load_workers_config
from laptop.core.execution_service import ExecutionService
from laptop.core.models import TaskRequest, TaskSource
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.execution.command_runner import CommandRunner
from laptop.integrations.phonebox import (
    GIB_TO_BYTES,
    FreshnessStatus,
    PhoneBoxClient,
    PhoneBoxPayloadError,
    PhoneBoxSecurityError,
    PhoneBoxUnavailableError,
    gb_to_bytes,
    map_state_to_snapshot,
    validate_loopback_url,
)
from laptop.integrations.phonebox.models import PhoneBoxStateResponse
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import WorkerRegistry
from laptop.workers.system import SystemWorker, register_system_operations


def _mock_transport(handler: Any) -> httpx.MockTransport:
    return httpx.MockTransport(handler)


class TestPhoneBoxClientAndMapper(unittest.TestCase):
    def test_loopback_url_validation(self) -> None:
        self.assertEqual(validate_loopback_url("http://127.0.0.1:8765/"), "http://127.0.0.1:8765")
        self.assertEqual(validate_loopback_url("http://localhost:9000"), "http://localhost:9000")
        self.assertEqual(validate_loopback_url("http://[::1]:8765"), "http://[::1]:8765")

        for bad in (
            "http://192.168.1.50:8765",
            "http://10.0.0.5:8765",
            "http://100.64.0.1:8765",
            "http://8.8.8.8:8765",
            "http://phonebox.local:8765",
            "http://user:pass@127.0.0.1:8765",
            "ftp://127.0.0.1:8765",
            "http://127.0.0.1:8765/api/state",
        ):
            with self.assertRaises(PhoneBoxSecurityError):
                validate_loopback_url(bad)

    def test_config_rejects_non_loopback_phonebox(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = Path(tmpdir) / "workers.yaml"
            cfg.write_text(
                "version: 1\nintegrations:\n  phonebox:\n    enabled: true\n"
                '    base_url: "http://192.168.1.10:8765"\n',
                encoding="utf-8",
            )
            with self.assertRaises(ConfigError):
                load_workers_config(cfg)

    def test_live_schema_mapping_and_gpu_deduplication(self) -> None:
        now = datetime.now(UTC)
        live_payload = {
            "ts": now.isoformat(),
            "pc": {
                "ts": now.isoformat(),
                "cpu": 18.4,
                "cpuName": "AMD Ryzen 5 5500U with Radeon Graphics",
                "cpuTemp": 52.5,
                "ramUsedGb": 6.0,
                "ramTotalGb": 16.0,
                "swapUsedGb": 0.5,
                "swapTotalGb": 8.0,
                "uptimeSec": 5400.0,
                "netDownBps": 204800.0,
                "netUpBps": 40960.0,
                "gpu": {"name": "AMD Radeon Graphics", "utilPct": 9.0, "vramTotalGb": 2.0},
                "gpus": [
                    {"name": "AMD Radeon Graphics", "utilPct": 9.0, "vramTotalGb": 2.0},
                    {"name": "Secondary", "utilPct": None},
                ],
                "disks": [{"mount": "/", "usedGb": 120.0, "totalGb": 476.0, "pct": 25.2}],
            },
        }
        client = PhoneBoxClient(
            base_url="http://127.0.0.1:8765",
            transport=_mock_transport(lambda _r: httpx.Response(200, json=live_payload)),
        )
        snap = asyncio.run(client.get_telemetry_snapshot())
        self.assertEqual(snap.freshness, FreshnessStatus.FRESH)
        self.assertEqual(snap.cpu.utilization_percent, 18.4)
        self.assertEqual(snap.cpu.model_name, "AMD Ryzen 5 5500U with Radeon Graphics")
        self.assertEqual(snap.cpu.temperature_c, 52.5)
        self.assertEqual(snap.network.download_bytes_per_sec, 204800.0)
        self.assertEqual(snap.network.upload_bytes_per_sec, 40960.0)
        self.assertEqual(snap.memory.used_bytes, 6 * GIB_TO_BYTES)
        self.assertEqual(snap.memory.total_bytes, 16 * GIB_TO_BYTES)
        self.assertEqual(snap.swap.used_bytes, round(0.5 * GIB_TO_BYTES))
        self.assertEqual(snap.swap.total_bytes, 8 * GIB_TO_BYTES)
        self.assertEqual(snap.uptime_seconds, 5400.0)
        # `pc.gpu` and `pc.gpus[0]` refer to the same GPU -> deduplicated to 2 total
        self.assertEqual(len(snap.gpus), 2)
        self.assertEqual(snap.gpus[0].name, "AMD Radeon Graphics")
        self.assertIsNone(snap.gpus[1].utilization_percent)
        self.assertEqual(len(snap.disks), 1)
        self.assertEqual(snap.disks[0].mount, "/")

    def test_empty_procs_groups_response_is_valid(self) -> None:
        c = PhoneBoxClient(
            transport=_mock_transport(
                lambda _r: httpx.Response(200, json={"total": 0, "groups": []})
            )
        )
        groups = asyncio.run(c.get_processes(limit=40))
        self.assertEqual(groups, [])

    def test_successful_state_mapping_and_unknown_fields_and_units(self) -> None:
        now = datetime.now(UTC)
        payload = {
            "ts": now.isoformat(),
            "extraTopField": "ignored",
            "pc": {
                "ts": now.isoformat(),
                "cpuPct": 24.5,
                "cpuTemp": 55.0,
                "cpuPower": 18.2,
                "cpuModel": "AMD Ryzen 5 5500U",
                "ramUsedGb": 8.0,
                "ramTotalGb": 16.0,
                "swapUsedGb": 1.0,
                "swapTotalGb": 4.0,
                "uptimeSec": 3600.0,
                "netDown": 120.5,
                "netUp": 30.2,
                "unknownPcField": 123,
                "gpus": [
                    {"name": "Radeon Vega", "utilPct": 12.0, "vramTotalGb": 2.0},
                    {"name": "Virtual", "utilPct": None},
                ],
                "disks": [{"mount": "/", "usedGb": 100.0, "totalGb": 500.0, "pct": 20.0}],
            },
        }
        client = PhoneBoxClient(
            base_url="http://127.0.0.1:8765",
            transport=_mock_transport(lambda req: httpx.Response(200, json=payload)),
        )
        snap = asyncio.run(client.get_telemetry_snapshot())
        self.assertEqual(snap.freshness, FreshnessStatus.FRESH)
        self.assertEqual(snap.cpu.utilization_percent, 24.5)
        self.assertEqual(snap.cpu.model_name, "AMD Ryzen 5 5500U")
        self.assertEqual(snap.memory.total_bytes, 16 * GIB_TO_BYTES)
        self.assertEqual(snap.memory.used_bytes, 8 * GIB_TO_BYTES)
        self.assertEqual(snap.memory.usage_percent, 50.0)
        self.assertEqual(len(snap.gpus), 2)
        self.assertIsNone(snap.gpus[1].utilization_percent)
        self.assertEqual(len(snap.disks), 1)
        self.assertIsNone(gb_to_bytes(None))

    def test_missing_pc_null_fields_and_stale_snapshot(self) -> None:
        state_no_pc = PhoneBoxStateResponse.model_validate({"ts": datetime.now(UTC).isoformat()})
        snap_unavail = map_state_to_snapshot(state_no_pc)
        self.assertEqual(snap_unavail.freshness, FreshnessStatus.UNAVAILABLE)
        self.assertIsNone(snap_unavail.cpu.utilization_percent)

        old_ts = datetime.now(UTC) - timedelta(seconds=30)
        state_stale = PhoneBoxStateResponse.model_validate(
            {"pc": {"ts": old_ts.isoformat(), "cpuPct": 10.0, "gpus": None}}
        )
        snap_stale = map_state_to_snapshot(state_stale, max_age_seconds=5)
        self.assertEqual(snap_stale.freshness, FreshnessStatus.STALE)
        self.assertEqual(snap_stale.gpus, [])

        # Missing timestamp must NOT be treated as FRESH
        state_no_ts = PhoneBoxStateResponse.model_validate(
            {"pc": {"cpuPct": 10.0, "ramUsedGb": 4.0, "ramTotalGb": 16.0, "uptimeSec": 100.0}}
        )
        snap_no_ts = map_state_to_snapshot(state_no_ts, max_age_seconds=5)
        self.assertEqual(snap_no_ts.freshness, FreshnessStatus.STALE)

        # Future timestamp beyond skew tolerance must be treated as STALE
        future_ts = datetime.now(UTC) + timedelta(hours=1)
        state_future = PhoneBoxStateResponse.model_validate(
            {
                "pc": {
                    "ts": future_ts.isoformat(),
                    "cpuPct": 10.0,
                    "ramUsedGb": 4.0,
                    "ramTotalGb": 16.0,
                    "uptimeSec": 100.0,
                }
            }
        )
        snap_future = map_state_to_snapshot(state_future, max_age_seconds=5)
        self.assertEqual(snap_future.freshness, FreshnessStatus.STALE)

        # Invalid timestamp rejected with PhoneBoxPayloadError
        c_bad_ts = PhoneBoxClient(
            transport=_mock_transport(
                lambda _r: httpx.Response(200, json={"pc": {"ts": "not-a-timestamp"}})
            )
        )
        with self.assertRaises(PhoneBoxPayloadError):
            asyncio.run(c_bad_ts.get_state())

    def test_error_handling_security_and_processes(self) -> None:
        # Malformed JSON
        c_bad_json = PhoneBoxClient(
            transport=_mock_transport(lambda _r: httpx.Response(200, content=b"{bad"))
        )
        with self.assertRaises(PhoneBoxPayloadError):
            asyncio.run(c_bad_json.get_state())

        # Oversized response
        c_big = PhoneBoxClient(
            max_response_bytes=10,
            transport=_mock_transport(
                lambda _r: httpx.Response(200, json={"pc": {"cpuModel": "x" * 100}})
            ),
        )
        with self.assertRaises(PhoneBoxPayloadError):
            asyncio.run(c_big.get_state())

        # Redirect rejection
        c_redir = PhoneBoxClient(
            transport=_mock_transport(
                lambda _r: httpx.Response(302, headers={"Location": "http://192.168.1.1/"})
            )
        )
        with self.assertRaises(PhoneBoxSecurityError):
            asyncio.run(c_redir.get_state())

        # HTTP 500
        c_500 = PhoneBoxClient(transport=_mock_transport(lambda _r: httpx.Response(500)))
        with self.assertRaises(PhoneBoxUnavailableError):
            asyncio.run(c_500.get_state())

        # Connection refused & timeout
        def _refuse(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("refused", request=req)

        def _timeout(req: httpx.Request) -> httpx.Response:
            raise httpx.ReadTimeout("timed out", request=req)

        with self.assertRaises(PhoneBoxUnavailableError):
            asyncio.run(PhoneBoxClient(transport=_mock_transport(_refuse)).get_state())
        with self.assertRaises(PhoneBoxUnavailableError):
            asyncio.run(PhoneBoxClient(transport=_mock_transport(_timeout)).get_state())

        # Forbidden endpoints never called
        seen_paths: list[str] = []

        def _proc_handler(req: httpx.Request) -> httpx.Response:
            seen_paths.append(req.url.path)
            assert req.method == "GET"
            if req.url.path == "/api/procs":
                return httpx.Response(
                    200,
                    json={
                        "procs": [{"group": "python", "count": 2, "cpuPct": 5.0, "memMb": 120.0}]
                    },
                )
            return httpx.Response(
                200,
                json={"procs": [{"pid": 1234, "name": "python3", "cpuPct": 2.5, "memMb": 60.0}]},
            )

        c_procs = PhoneBoxClient(transport=_mock_transport(_proc_handler))
        groups = asyncio.run(c_procs.get_processes(limit=10))
        details = asyncio.run(c_procs.get_process_detail("python"))
        self.assertEqual(len(groups), 1)
        self.assertEqual(details[0].pid, 1234)
        self.assertEqual(seen_paths, ["/api/procs", "/api/procs/detail"])

        for forbidden in ("/api/procs/kill", "/api/apps/open", "/api/run/ls"):
            with self.assertRaises(PhoneBoxSecurityError):
                asyncio.run(c_procs._get_json(forbidden))


class TestSystemWorkerWithPhoneBox(unittest.TestCase):
    def _build(self, tmpdir: str, pb_client: PhoneBoxClient) -> tuple[Orchestrator, Database]:
        db = Database(Path(tmpdir) / "pb_sys.db")
        db.migrate()
        task_repo = TaskRepository(db)
        approval_repo = ApprovalRepository(db)
        audit_repo = AuditRepository(db)

        op_reg = OperationRegistry()
        register_system_operations(op_reg)
        op_reg.freeze()

        policy = PolicyEngine(PermissionsConfig())
        runner = CommandRunner(op_reg)
        exec_svc = ExecutionService(op_reg, policy, runner, approval_repo, audit_repo, task_repo)
        worker_reg = WorkerRegistry(platform_name="linux", operation_registry=op_reg)
        worker_reg.register(SystemWorker(exec_svc, op_reg, phonebox_client=pb_client))
        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        return orch, db

    def test_system_worker_uses_phonebox_and_falls_back_when_unavailable(self) -> None:
        now = datetime.now(UTC)
        payload = {
            "pc": {
                "ts": now.isoformat(),
                "cpuPct": 33.3,
                "cpuModel": "Mocked PhoneBox CPU",
                "ramUsedGb": 4.0,
                "ramTotalGb": 16.0,
                "swapUsedGb": 0.0,
                "swapTotalGb": 2.0,
                "uptimeSec": 7200.0,
            }
        }
        pb_ok = PhoneBoxClient(
            transport=_mock_transport(
                lambda _r: httpx.Response(200, content=json.dumps(payload).encode("utf-8"))
            )
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._build(tmpdir, pb_ok)
            task, _ = orch.submit_and_run(
                TaskRequest(request_id="pb-sys-1", source=TaskSource.API, intent="get_system_info")
            )
            self.assertEqual(task.state, TaskState.COMPLETED)
            by_comp = {f.component: f for f in task.diagnostics}
            self.assertEqual(by_comp["system.resources.cpu"].details["source"], "phonebox")
            self.assertEqual(by_comp["system.resources.cpu"].details["utilization_percent"], 33.3)
            self.assertEqual(by_comp["system.resources.memory"].details["source"], "phonebox")
            self.assertEqual(by_comp["system.resources.uptime"].details["source"], "phonebox")
            self.assertIn("kernel_release", by_comp["system.resources.os_info"].details)
            db.close()

        # Unavailable PhoneBox falls back cleanly to local /proc collectors
        def _down(req: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("down", request=req)

        pb_down = PhoneBoxClient(transport=_mock_transport(_down))
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._build(tmpdir, pb_down)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="pb-sys-down",
                    source=TaskSource.API,
                    intent="get_system_info",
                    parameters={"sample_interval_ms": 100},
                )
            )
            self.assertEqual(task.state, TaskState.COMPLETED)
            self.assertEqual(len(task.diagnostics), 4)
            by_comp_down = {f.component: f for f in task.diagnostics}
            self.assertEqual(by_comp_down["system.resources.cpu"].details["source"], "local")
            self.assertIn("available_metrics", by_comp_down["system.resources.cpu"].details)
            db.close()

        # Stale PhoneBox snapshot must NOT override local fallback
        stale_payload = {
            "pc": {
                "ts": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
                "cpuPct": 99.9,
                "ramUsedGb": 15.0,
                "ramTotalGb": 16.0,
                "uptimeSec": 10.0,
            }
        }
        pb_stale = PhoneBoxClient(
            snapshot_max_age_seconds=5,
            transport=_mock_transport(
                lambda _r: httpx.Response(200, content=json.dumps(stale_payload).encode("utf-8"))
            ),
        )
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._build(tmpdir, pb_stale)
            task, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="pb-sys-stale",
                    source=TaskSource.API,
                    intent="check_cpu_usage",
                    parameters={"sample_interval_ms": 100},
                )
            )
            self.assertEqual(task.state, TaskState.COMPLETED)
            self.assertEqual(task.diagnostics[0].details["source"], "local")
            db.close()

        # Inside a running event loop, SystemWorker still succeeds without RuntimeError
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, db = self._build(tmpdir, pb_ok)

            async def _run_in_loop() -> None:
                task, _ = orch.submit_and_run(
                    TaskRequest(
                        request_id="pb-in-loop",
                        source=TaskSource.API,
                        intent="check_cpu_usage",
                    )
                )
                self.assertEqual(task.state, TaskState.COMPLETED)
                self.assertEqual(task.diagnostics[0].details["source"], "phonebox")

            asyncio.run(_run_in_loop())
            db.close()


if __name__ == "__main__":
    unittest.main()
