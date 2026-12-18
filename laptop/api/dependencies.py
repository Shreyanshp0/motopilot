"""Application container and dependency providers for FastAPI routes."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Annotated

from fastapi import Depends, Request

from laptop.core.config import AppConfig, load_app_config
from laptop.core.execution_service import ExecutionService
from laptop.core.objective_service import ObjectiveService
from laptop.core.operation_registry import OperationRegistry
from laptop.core.orchestrator import Orchestrator
from laptop.core.policy_engine import PolicyEngine
from laptop.core.task_service import TaskService
from laptop.execution.command_runner import CommandRunner
from laptop.execution.native_runner import NativeRunner
from laptop.integrations.mobile_worker import MobileWorkerClient
from laptop.integrations.phonebox import PhoneBoxClient
from laptop.storage.approval_repository import ApprovalRepository
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.plan_repository import PlanRepository
from laptop.storage.task_repository import TaskRepository
from laptop.supervisor.capability_resolver import CapabilityResolver
from laptop.supervisor.planner import DeterministicPlanner
from laptop.supervisor.service import SupervisorService
from laptop.workers.base import WorkerRegistry
from laptop.workers.connectivity import ConnectivityWorker, register_bluetooth_operations
from laptop.workers.system import SystemWorker, register_system_operations


@dataclass
class AppContainer:
    config: AppConfig
    db: Database
    operation_registry: OperationRegistry
    worker_registry: WorkerRegistry
    task_repo: TaskRepository
    approval_repo: ApprovalRepository
    audit_repo: AuditRepository
    task_service: TaskService
    orchestrator: Orchestrator
    objective_repo: ObjectiveRepository | None = None
    objective_service: ObjectiveService | None = None
    plan_repo: PlanRepository | None = None
    supervisor_service: SupervisorService | None = None
    mobile_worker_client: MobileWorkerClient | None = None


def build_container(
    config_dir: Path | str = Path("configs"),
    db_path: Path | str = Path("data/motopilot.db"),
) -> AppContainer:
    config = load_app_config(config_dir)
    db = Database(db_path)
    db.migrate()

    task_repo = TaskRepository(db)
    approval_repo = ApprovalRepository(
        db, default_ttl_seconds=config.permissions.approval.default_ttl_seconds
    )
    audit_repo = AuditRepository(db)

    op_reg = OperationRegistry()
    register_bluetooth_operations(op_reg)
    register_system_operations(op_reg)
    op_reg.freeze()

    policy = PolicyEngine(config.permissions)
    runner = CommandRunner(op_reg)
    native_runner = NativeRunner(
        op_reg,
        max_concurrent=config.permissions.execution.max_concurrent_native,
    )
    exec_svc = ExecutionService(
        op_reg,
        policy,
        runner,
        approval_repo,
        audit_repo,
        task_repo,
        native_runner=native_runner,
    )

    worker_reg = WorkerRegistry(operation_registry=op_reg)
    conn_cfg = config.workers.workers.get("connectivity") or config.workers.workers.get("bluetooth")
    if conn_cfg is not None and conn_cfg.enabled:
        worker_reg.register(ConnectivityWorker(exec_svc, op_reg))
    pb_cfg = config.workers.integrations.phonebox
    pb_client = (
        PhoneBoxClient(
            base_url=pb_cfg.base_url,
            timeout_seconds=float(pb_cfg.timeout_seconds),
            snapshot_max_age_seconds=pb_cfg.snapshot_max_age_seconds,
            max_response_bytes=pb_cfg.max_response_bytes,
        )
        if pb_cfg.enabled
        else None
    )

    sys_cfg = config.workers.workers.get("system")
    if sys_cfg is not None and sys_cfg.enabled:
        worker_reg.register(SystemWorker(exec_svc, op_reg, phonebox_client=pb_client))

    mw_cfg = config.workers.integrations.mobile_worker
    mw_client = (
        MobileWorkerClient(
            base_url=mw_cfg.base_url,
            token=mw_cfg.token,
            timeout_seconds=float(mw_cfg.timeout_seconds),
            max_response_bytes=mw_cfg.max_response_bytes,
        )
        if mw_cfg.enabled
        else None
    )

    objective_repo = ObjectiveRepository(db, task_repo=task_repo)
    objective_service = ObjectiveService(objective_repo, task_repo, audit_repo)
    plan_repo = PlanRepository(db)
    capability_resolver = CapabilityResolver(worker_reg)
    supervisor_service = SupervisorService(
        objective_repo=objective_repo,
        plan_repo=plan_repo,
        capability_resolver=capability_resolver,
        planner=DeterministicPlanner(),
        audit_repo=audit_repo,
    )

    task_svc = TaskService(
        task_repo,
        audit_repo,
        on_state_change=objective_service.on_task_state_changed,
    )
    orchestrator = Orchestrator(
        worker_reg, policy, exec_svc, task_svc, task_repo, approval_repo, audit_repo
    )
    return AppContainer(
        config=config,
        db=db,
        operation_registry=op_reg,
        worker_registry=worker_reg,
        task_repo=task_repo,
        approval_repo=approval_repo,
        audit_repo=audit_repo,
        task_service=task_svc,
        orchestrator=orchestrator,
        objective_repo=objective_repo,
        objective_service=objective_service,
        plan_repo=plan_repo,
        supervisor_service=supervisor_service,
        mobile_worker_client=mw_client,
    )


def get_container(request: Request) -> AppContainer:
    return request.app.state.container  # type: ignore[no-any-return]


ContainerDep = Annotated[AppContainer, Depends(get_container)]
