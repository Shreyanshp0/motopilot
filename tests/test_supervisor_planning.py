"""Comprehensive unit and API tests for M3.1: Supervisor Agent Foundation."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi.testclient import TestClient
from pydantic import ValidationError

from laptop.api.app import create_app
from laptop.api.dependencies import build_container
from laptop.core.models import (
    ActionResult,
    DiagnosticFinding,
    ProposedAction,
    TaskRecord,
    VerificationResult,
)
from laptop.core.objective_models import ObjectiveNotFoundError, ObjectiveRecord
from laptop.storage.audit_repository import AuditRepository
from laptop.storage.database import Database
from laptop.storage.objective_repository import ObjectiveRepository
from laptop.storage.plan_repository import PlanRepository
from laptop.supervisor.capability_resolver import CapabilityResolver
from laptop.supervisor.exceptions import PlanningError, PlanValidationError
from laptop.supervisor.models import ExecutionPlan, PlanStatus, PlanStep
from laptop.supervisor.planner import DeterministicPlanner
from laptop.supervisor.service import SupervisorService, validate_plan_dependencies
from laptop.workers.base import BaseWorker, WorkerError
from laptop.workers.registry import WorkerRegistry


class _MockWorker(BaseWorker):
    name = "connectivity"
    description = "Mock connectivity worker"

    def supported_intents(self) -> tuple[str, ...]:
        return ("diagnose_bluetooth", "repair_bluetooth")

    def validate_parameters(self, intent: str, parameters: dict[str, Any]) -> dict[str, Any]:
        if parameters:
            raise WorkerError("No parameters expected")
        return {}

    def diagnose(self, task: TaskRecord) -> list[DiagnosticFinding]:
        raise AssertionError("Supervisor planning must never execute worker diagnose()")

    def propose_actions(
        self, task: TaskRecord, findings: list[DiagnosticFinding]
    ) -> list[ProposedAction]:
        raise AssertionError("Supervisor planning must never propose actions directly")

    def execute_action(self, action: ProposedAction, dry_run: bool = False) -> ActionResult:
        raise AssertionError("Supervisor planning must never execute actions")

    def verify(self, task: TaskRecord, results: list[ActionResult]) -> VerificationResult:
        raise AssertionError("Supervisor planning must never verify actions")


class _UnavailableWorker(_MockWorker):
    name = "offline_worker"

    def supported_intents(self) -> tuple[str, ...]:
        return ("offline_intent",)

    def required_binaries(self) -> tuple[str, ...]:
        return ("nonexistent_binary_xyz",)


class TestSupervisorModelsAndValidation(unittest.TestCase):
    def test_plan_step_rejects_executable_parameters(self) -> None:
        for bad_key in ("command", "shell", "argv", "command_builder", "executable", "script"):
            with self.assertRaises(ValidationError):
                PlanStep(
                    order=1,
                    title="Bad",
                    description="Bad",
                    worker_id="connectivity",
                    intent="diagnose_bluetooth",
                    parameters={bad_key: "rm -rf /"},
                )

    def test_dependency_validation_cases(self) -> None:
        s1 = uuid4()
        s2 = uuid4()
        s3 = uuid4()

        # Valid topological order
        valid_steps = [
            PlanStep(
                step_id=s1,
                order=1,
                title="Step 1",
                description="First",
                worker_id="connectivity",
                intent="diagnose_bluetooth",
            ),
            PlanStep(
                step_id=s2,
                order=2,
                title="Step 2",
                description="Second",
                worker_id="connectivity",
                intent="repair_bluetooth",
                depends_on=[s1],
            ),
        ]
        self.assertEqual(validate_plan_dependencies(valid_steps), [])

        # Self dependency
        self_dep = [
            PlanStep(
                step_id=s1,
                order=1,
                title="Self",
                description="Self",
                worker_id="connectivity",
                intent="diagnose_bluetooth",
                depends_on=[s1],
            )
        ]
        self.assertTrue(any("itself" in e for e in validate_plan_dependencies(self_dep)))

        # Missing dependency
        missing_dep = [
            PlanStep(
                step_id=s1,
                order=1,
                title="Missing",
                description="Missing",
                worker_id="connectivity",
                intent="diagnose_bluetooth",
                depends_on=[s3],
            )
        ]
        self.assertTrue(any("missing" in e for e in validate_plan_dependencies(missing_dep)))

        # Duplicate dependency
        dup_dep = [
            valid_steps[0],
            PlanStep(
                step_id=s2,
                order=2,
                title="Dup",
                description="Dup",
                worker_id="connectivity",
                intent="repair_bluetooth",
                depends_on=[s1, s1],
            ),
        ]
        self.assertTrue(any("duplicate" in e for e in validate_plan_dependencies(dup_dep)))

        # Cycle / backward order
        backward = [
            PlanStep(
                step_id=s1,
                order=1,
                title="A",
                description="A",
                worker_id="connectivity",
                intent="diagnose_bluetooth",
                depends_on=[s2],
            ),
            PlanStep(
                step_id=s2,
                order=2,
                title="B",
                description="B",
                worker_id="connectivity",
                intent="repair_bluetooth",
                depends_on=[s1],
            ),
        ]
        self.assertTrue(len(validate_plan_dependencies(backward)) > 0)


class TestSupervisorServiceAndPersistence(unittest.TestCase):
    def _setup(
        self, tmpdir: str
    ) -> tuple[SupervisorService, ObjectiveRepository, PlanRepository, Database]:
        db = Database(Path(tmpdir) / "sup.db")
        db.migrate()
        obj_repo = ObjectiveRepository(db)
        plan_repo = PlanRepository(db)
        audit_repo = AuditRepository(db)

        w_reg = WorkerRegistry(platform_name="linux", which_fn=lambda b: None)
        w_reg.register(_MockWorker())
        w_reg.register(_UnavailableWorker())

        resolver = CapabilityResolver(w_reg)
        svc = SupervisorService(
            objective_repo=obj_repo,
            plan_repo=plan_repo,
            capability_resolver=resolver,
            planner=DeterministicPlanner(),
            audit_repo=audit_repo,
        )
        return svc, obj_repo, plan_repo, db

    def test_create_retrieve_and_version_plans_without_executing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            svc, obj_repo, _, db = self._setup(tmpdir)
            obj = ObjectiveRecord(title="Diagnose and fix Bluetooth")
            obj_repo.create(obj)

            p1 = svc.create_plan(obj.id)
            self.assertEqual(p1.version, 1)
            self.assertEqual(p1.status, PlanStatus.VALIDATED)
            self.assertEqual(len(p1.steps), 2)
            self.assertEqual(p1.steps[1].depends_on, [p1.steps[0].step_id])

            p2 = svc.create_plan(obj.id)
            self.assertEqual(p2.version, 2)
            self.assertEqual(len(svc.list_plans(obj.id)), 2)

            loaded = svc.get_plan(p1.plan_id)
            self.assertIsNotNone(loaded)
            assert loaded is not None
            self.assertEqual(loaded.plan_id, p1.plan_id)
            db.close()

    def test_capability_and_unmapped_objective_rejections(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            svc, obj_repo, plan_repo, db = self._setup(tmpdir)

            # Missing objective
            with self.assertRaises(ObjectiveNotFoundError):
                svc.create_plan(uuid4())

            # Unmappable natural-language objective raises PlanningError
            unmapped = ObjectiveRecord(title="Make me a sandwich")
            obj_repo.create(unmapped)
            with self.assertRaises(PlanningError):
                svc.create_plan(unmapped.id)

            # Draft with unsupported worker / intent / unavailable worker cannot be validated
            bad_obj = ObjectiveRecord(title="Bad plan target")
            obj_repo.create(bad_obj)
            draft = ExecutionPlan(
                objective_id=bad_obj.id,
                version=1,
                status=PlanStatus.DRAFT,
                steps=[
                    PlanStep(
                        order=1,
                        title="Unknown worker",
                        description="Bad",
                        worker_id="unknown_worker",
                        intent="diagnose_bluetooth",
                    ),
                    PlanStep(
                        order=2,
                        title="Unsupported intent",
                        description="Bad",
                        worker_id="connectivity",
                        intent="wipe_disk",
                    ),
                    PlanStep(
                        order=3,
                        title="Unavailable worker",
                        description="Bad",
                        worker_id="offline_worker",
                        intent="offline_intent",
                    ),
                ],
            )
            plan_repo.create(draft)
            with self.assertRaises(PlanValidationError):
                svc.validate_plan(draft.plan_id)

            reloaded = svc.get_plan(draft.plan_id)
            assert reloaded is not None
            self.assertEqual(reloaded.status, PlanStatus.DRAFT)
            self.assertEqual(len(reloaded.validation_errors), 3)
            db.close()


class TestSupervisorAPI(unittest.TestCase):
    def test_plan_endpoints_auth_and_errors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            container = build_container(
                config_dir=Path("configs"),
                db_path=Path(tmpdir) / "plans_api.db",
            )
            app = create_app(api_token="plan-secret", container=container)
            client = TestClient(app)
            headers = {"Authorization": "Bearer plan-secret"}
            try:
                # Auth required
                self.assertEqual(client.get(f"/plans/{uuid4()}").status_code, 401)
                self.assertEqual(client.get(f"/plans/{uuid4()}", headers=headers).status_code, 404)
                self.assertEqual(
                    client.post(f"/objectives/{uuid4()}/plans", headers=headers).status_code,
                    404,
                )

                # Create objective and generate plan
                obj_res = client.post(
                    "/objectives",
                    headers=headers,
                    json={"title": "Check system info"},
                )
                self.assertEqual(obj_res.status_code, 201)
                obj_id = obj_res.json()["id"]

                p_res = client.post(f"/objectives/{obj_id}/plans", headers=headers)
                self.assertEqual(p_res.status_code, 201)
                plan_id = p_res.json()["plan_id"]
                self.assertEqual(p_res.json()["status"], "validated")
                self.assertEqual(p_res.json()["steps"][0]["intent"], "get_system_info")

                listed = client.get(f"/objectives/{obj_id}/plans", headers=headers)
                self.assertEqual(listed.status_code, 200)
                self.assertEqual(len(listed.json()), 1)

                got = client.get(f"/plans/{plan_id}", headers=headers)
                self.assertEqual(got.status_code, 200)

                val = client.post(f"/plans/{plan_id}/validate", headers=headers)
                self.assertEqual(val.status_code, 200)
                self.assertEqual(val.json()["status"], "validated")

                # Unmappable objective -> 422
                bad_obj = client.post(
                    "/objectives",
                    headers=headers,
                    json={"title": "Unmapped arbitrary request"},
                ).json()["id"]
                bad_plan = client.post(f"/objectives/{bad_obj}/plans", headers=headers)
                self.assertEqual(bad_plan.status_code, 422)
            finally:
                container.db.close()


if __name__ == "__main__":
    unittest.main()
