"""Unit, security, and integration tests for Phase 2: SystemWorker."""

from __future__ import annotations

import tempfile
import unittest
from datetime import UTC, datetime
from pathlib import Path

from fastapi.testclient import TestClient

from laptop.api.app import create_app
from laptop.api.dependencies import build_container
from laptop.core.config import PermissionsConfig
from laptop.core.execution_service import ExecutionService
from laptop.core.models import DiagnosticFinding, TaskRecord, TaskRequest, TaskSource
from laptop.core.operation_models import OperationError
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.core.task_states import TaskState
from laptop.execution.command_runner import CommandRunner
from laptop.security.permissions import PermissionLevel
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.task_repository import TaskRepository
from laptop.workers.base import WorkerError, WorkerRegistry
from laptop.workers.system import SystemWorker, register_system_operations
from laptop.workers.system.intents import (
    INTENT_CHECK_CPU_USAGE,
    INTENT_CHECK_MEMORY_USAGE,
    INTENT_CHECK_OS_INFO,
    INTENT_CHECK_SYSTEM_UPTIME,
    INTENT_GET_SYSTEM_INFO,
)
from laptop.workers.system.operations import SYSTEM_OPERATIONS
from laptop.workers.system.resources.cpu import collect_cpu_info
from laptop.workers.system.resources.memory import collect_memory_info
from laptop.workers.system.resources.os_info import collect_os_info
from laptop.workers.system.resources.uptime import collect_uptime_info, format_uptime


class TestSystemCollectors(unittest.TestCase):
    def test_cpu_collector_valid_and_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            stat = Path(tmpdir) / "stat"
            cpuinfo = Path(tmpdir) / "cpuinfo"
            cpuinfo.write_text("processor\t: 0\nmodel name\t: Ryzen Test\n", encoding="utf-8")

            samples = iter(
                [
                    "cpu  100 0 50 800 50 0 0 0\n",
                    "cpu  200 0 100 850 50 0 0 0\n",
                ]
            )

            def _sleep(_sec: float) -> None:
                stat.write_text(next(samples), encoding="utf-8")

            stat.write_text(next(samples), encoding="utf-8")
            info = collect_cpu_info(
                sample_interval_ms=100,
                stat_path=stat,
                cpuinfo_path=cpuinfo,
                sleep_fn=_sleep,
            )
            # total_delta = (200+100+850+50) - (100+50+800+50) = 1200 - 1000 = 200
            # idle_delta = (850+50) - (800+50) = 50 -> util = 75.0%
            self.assertEqual(info["utilization_percent"], 75.0)
            self.assertEqual(info["model_name"], "Ryzen Test")
            self.assertEqual(info["logical_cpus"], 1)

            # Zero delta
            stat.write_text("cpu  100 0 50 800 50 0 0 0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_cpu_info(stat_path=stat, cpuinfo_path=cpuinfo, sleep_fn=lambda _: None)

            # Negative counter delta
            neg = iter(["cpu  200 0 50 800 50\n", "cpu  100 0 50 800 50\n"])
            stat.write_text(next(neg), encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_cpu_info(
                    stat_path=stat,
                    cpuinfo_path=cpuinfo,
                    sleep_fn=lambda _: stat.write_text(next(neg), encoding="utf-8"),  # type: ignore[arg-type]
                )

            # Malformed counters
            stat.write_text("cpu  abc 0 0 0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_cpu_info(stat_path=stat, sleep_fn=lambda _: None)

            # Missing /proc/stat
            with self.assertRaises(FileNotFoundError):
                collect_cpu_info(stat_path=Path(tmpdir) / "missing_stat", sleep_fn=lambda _: None)

            # Invalid sampling intervals
            with self.assertRaises(ValueError):
                collect_cpu_info(sample_interval_ms=50)
            with self.assertRaises(ValueError):
                collect_cpu_info(sample_interval_ms=2000)

            # Missing cpuinfo falls back to os.cpu_count() and "unknown" model
            stat.write_text("cpu  100 0 0 100\n", encoding="utf-8")
            s2 = iter(["cpu  150 0 0 150\n"])
            fallback = collect_cpu_info(
                stat_path=stat,
                cpuinfo_path=Path(tmpdir) / "missing_cpuinfo",
                sleep_fn=lambda _: stat.write_text(next(s2), encoding="utf-8"),  # type: ignore[arg-type]
            )
            self.assertEqual(fallback["model_name"], "unknown")
            self.assertIsNotNone(fallback["logical_cpus"])

    def test_memory_collector_valid_and_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mem = Path(tmpdir) / "meminfo"
            mem.write_text(
                "MemTotal:       10000 kB\n"
                "MemFree:         2000 kB\n"
                "MemAvailable:    6000 kB\n"
                "Buffers:          500 kB\n"
                "Cached:          1500 kB\n"
                "SwapTotal:       4000 kB\n"
                "SwapFree:        3000 kB\n",
                encoding="utf-8",
            )
            info = collect_memory_info(mem)
            self.assertEqual(info["total_bytes"], 10000 * 1024)
            self.assertEqual(info["available_bytes"], 6000 * 1024)
            self.assertEqual(info["used_bytes"], 4000 * 1024)
            self.assertEqual(info["usage_percent"], 40.0)
            self.assertEqual(info["swap_used_bytes"], 1000 * 1024)
            self.assertEqual(info["swap_usage_percent"], 25.0)

            # Missing MemAvailable fallback
            mem.write_text(
                "MemTotal: 10000 kB\nMemFree: 2000 kB\nBuffers: 500 kB\nCached: 1500 kB\n",
                encoding="utf-8",
            )
            fb = collect_memory_info(mem)
            self.assertEqual(fb["available_source"], "MemFree+Buffers+Cached")
            self.assertEqual(fb["available_bytes"], 4000 * 1024)
            self.assertEqual(fb["swap_total_bytes"], 0)

            # Zero MemTotal, negative values, malformed values
            mem.write_text("MemTotal: 0 kB\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_memory_info(mem)

            mem.write_text("MemTotal: -10 kB\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_memory_info(mem)

            mem.write_text("MemTotal: notanint kB\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_memory_info(mem)

    def test_uptime_and_os_info_collectors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            up = Path(tmpdir) / "uptime"
            up.write_text("90061.50 12345.00\n", encoding="utf-8")
            u = collect_uptime_info(up, now=datetime(2026, 12, 17, 12, 0, 0, tzinfo=UTC))
            self.assertEqual(u["human_readable"], "1d 1h 1m 1s")
            self.assertEqual(format_uptime(65), "1m 5s")

            up.write_text("bad_val 0\n", encoding="utf-8")
            with self.assertRaises(ValueError):
                collect_uptime_info(up)
            with self.assertRaises(FileNotFoundError):
                collect_uptime_info(Path(tmpdir) / "missing")

            os_rel = Path(tmpdir) / "os-release"
            os_rel.write_text(
                'ID=fedora\nPRETTY_NAME="Fedora Linux 45"\nVERSION_ID=\'45\'\n',
                encoding="utf-8",
            )
            os_info = collect_os_info(os_rel)
            self.assertEqual(os_info["distro_id"], "fedora")
            self.assertEqual(os_info["distro_name"], "Fedora Linux 45")
            self.assertEqual(os_info["distro_version"], "45")

            # Missing os-release falls back to kernel info
            fb = collect_os_info(Path(tmpdir) / "missing_os")
            self.assertEqual(fb["distro_id"], "unknown")
            self.assertTrue(bool(fb["kernel_release"]))


class TestSystemWorkerAndSecurity(unittest.TestCase):
    def _build_orchestrator(self, tmpdir: str) -> tuple[Orchestrator, OperationRegistry, Database]:
        db = Database(Path(tmpdir) / "sys.db")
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
        worker_reg.register(SystemWorker(exec_svc, op_reg))
        task_svc = TaskService(task_repo, audit_repo)
        orch = Orchestrator(
            worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
        )
        return orch, op_reg, db

    def test_system_worker_operations_and_security_properties(self) -> None:
        for op in SYSTEM_OPERATIONS:
            self.assertEqual(op.worker, "system")
            self.assertEqual(op.permission_level, PermissionLevel.READ_ONLY)
            self.assertFalse(op.requires_approval)
            self.assertIsNotNone(op.native_handler)
            self.assertIsNone(op.command_builder)

        reg = OperationRegistry()
        register_system_operations(reg)
        with self.assertRaises(OperationError):
            reg.resolve_native_handler("system.resources.cpu", {"sample_interval_ms": 50})
        with self.assertRaises(OperationError):
            reg.resolve_native_handler("system.resources.cpu", {"cmd": "; rm -rf /"})

    def test_orchestrator_runs_all_system_intents_with_real_proc(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            orch, _, db = self._build_orchestrator(tmpdir)
            for idx, intent in enumerate(
                (
                    INTENT_CHECK_CPU_USAGE,
                    INTENT_CHECK_MEMORY_USAGE,
                    INTENT_CHECK_SYSTEM_UPTIME,
                    INTENT_CHECK_OS_INFO,
                    INTENT_GET_SYSTEM_INFO,
                ),
                start=1,
            ):
                params = {"sample_interval_ms": 100} if intent == INTENT_CHECK_CPU_USAGE else {}
                task, _ = orch.submit_and_run(
                    TaskRequest(
                        request_id=f"sys-{idx}",
                        source=TaskSource.API,
                        intent=intent,
                        parameters=params,
                    )
                )
                self.assertEqual(task.state, TaskState.COMPLETED)
                self.assertEqual(task.proposed_actions, [])
                self.assertTrue(len(task.diagnostics) >= 1)

            # Invalid parameter rejected cleanly -> FAILED
            bad, _ = orch.submit_and_run(
                TaskRequest(
                    request_id="sys-bad",
                    source=TaskSource.API,
                    intent=INTENT_CHECK_MEMORY_USAGE,
                    parameters={"extra": "nope"},
                )
            )
            self.assertEqual(bad.state, TaskState.FAILED)
            db.close()

    def test_partial_failure_returns_successful_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(Path(tmpdir) / "partial.db")
            db.migrate()
            task_repo = TaskRepository(db)
            approval_repo = ApprovalRepository(db)
            audit_repo = AuditRepository(db)

            op_reg = OperationRegistry()
            register_system_operations(op_reg)
            # Replace memory handler? No, simulate by mocking collector failure via ExecutionService?
            # Instead, register custom op_reg? Keep clean: test verify() directly on partial diagnostics.
            op_reg.freeze()
            policy = PolicyEngine(PermissionsConfig())
            runner = CommandRunner(op_reg)
            exec_svc = ExecutionService(op_reg, policy, runner, approval_repo, audit_repo, task_repo)
            worker = SystemWorker(exec_svc, op_reg)

            task = TaskRecord(
                request=TaskRequest(
                    request_id="partial-1",
                    source=TaskSource.API,
                    intent=INTENT_GET_SYSTEM_INFO,
                )
            )

            task.diagnostics = [
                DiagnosticFinding("system.resources.cpu", "ok", "ok"),
                DiagnosticFinding("system.resources.memory", "error", "failed"),
            ]
            verif = worker.verify(task, [])
            self.assertTrue(verif.verified)
            self.assertIn("1/2", verif.summary)
            db.close()

    def test_integration_both_workers_enabled_in_api(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg_dir = Path(tmpdir) / "configs"
            cfg_dir.mkdir()
            (cfg_dir / "permissions.yaml").write_text(
                Path("configs/permissions.yaml").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            workers_yaml = Path("configs/workers.yaml").read_text(encoding="utf-8")
            # Enable system worker in test config
            workers_yaml = workers_yaml.replace(
                "  system:\n    enabled: false",
                "  system:\n    enabled: true",
            )
            (cfg_dir / "workers.yaml").write_text(workers_yaml, encoding="utf-8")

            container = build_container(config_dir=cfg_dir, db_path=Path(tmpdir) / "both.db")
            try:
                app = create_app(api_token="tok", container=container)
                client = TestClient(app)
                h = client.get("/health").json()
                self.assertEqual(h["workers_registered"], 2)
                self.assertEqual(h["operations_registered"], 12)

                res = client.post(
                    "/tasks",
                    headers={"Authorization": "Bearer tok"},
                    json={
                        "request_id": "system-info-001",
                        "intent": "get_system_info",
                        "parameters": {"sample_interval_ms": 100},
                        "timeout_seconds": 15,
                    },
                )
                self.assertEqual(res.status_code, 201)
                body = res.json()
                self.assertEqual(body["state"], "COMPLETED")
                self.assertEqual(len(body["diagnostics"]), 4)
            finally:
                container.db.close()

    def test_mismatched_system_operation_registration_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            db = Database(Path(tmpdir) / "mismatch.db")
            db.migrate()
            op_reg = OperationRegistry()
            # Intentionally omit system operations
            op_reg.freeze()
            policy = PolicyEngine(PermissionsConfig())
            runner = CommandRunner(op_reg)
            exec_svc = ExecutionService(
                op_reg,
                policy,
                runner,
                ApprovalRepository(db),
                AuditRepository(db),
                TaskRepository(db),
            )
            worker_reg = WorkerRegistry(operation_registry=op_reg)
            with self.assertRaises(WorkerError):
                worker_reg.register(SystemWorker(exec_svc, op_reg))
            db.close()


if __name__ == "__main__":
    unittest.main()
