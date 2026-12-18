"""SQLite repository for persistent ExecutionPlans and PlanSteps."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from uuid import UUID

from laptop.storage.database import Database
from laptop.supervisor.exceptions import PlanNotFoundError
from laptop.supervisor.models import ExecutionPlan, PlanStatus, PlanStep, PlanStepStatus


def _dt_to_str(dt: datetime) -> str:
    return dt.astimezone(UTC).isoformat()


def _str_to_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class PlanRepository:
    """Persists ExecutionPlans and their ordered PlanSteps atomically in SQLite."""

    def __init__(self, db: Database) -> None:
        self._db = db

    @staticmethod
    def _row_to_step(row: sqlite3.Row) -> PlanStep:
        return PlanStep(
            step_id=UUID(row["step_id"]),
            order=int(row["step_order"]),
            title=row["title"],
            description=row["description"],
            worker_id=row["worker_id"],
            intent=row["intent"],
            parameters=json.loads(row["parameters_json"]),
            depends_on=[UUID(x) for x in json.loads(row["depends_on_json"])],
            status=PlanStepStatus(row["status"]),
            task_id=row["task_id"],
        )

    @staticmethod
    def _row_to_plan(row: sqlite3.Row, steps: list[PlanStep]) -> ExecutionPlan:
        return ExecutionPlan(
            plan_id=UUID(row["plan_id"]),
            objective_id=UUID(row["objective_id"]),
            version=int(row["version"]),
            status=PlanStatus(row["status"]),
            steps=steps,
            created_at=_str_to_dt(row["created_at"]),
            updated_at=_str_to_dt(row["updated_at"]),
            reasoning_summary=row["reasoning_summary"],
            validation_errors=json.loads(row["validation_errors_json"]),
        )

    def next_version(self, objective_id: UUID | str) -> int:
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS m FROM execution_plans WHERE objective_id = ?",
                (str(objective_id),),
            ).fetchone()
        return (int(row["m"]) + 1) if row is not None else 1

    def create(self, plan: ExecutionPlan) -> ExecutionPlan:
        with self._db.transaction(immediate=True) as conn:
            conn.execute(
                """
                INSERT INTO execution_plans (
                    plan_id, objective_id, version, status, reasoning_summary,
                    validation_errors_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    str(plan.plan_id),
                    str(plan.objective_id),
                    plan.version,
                    plan.status.value,
                    plan.reasoning_summary,
                    json.dumps(plan.validation_errors),
                    _dt_to_str(plan.created_at),
                    _dt_to_str(plan.updated_at),
                ),
            )
            for step in plan.steps:
                conn.execute(
                    """
                    INSERT INTO execution_plan_steps (
                        step_id, plan_id, step_order, title, description,
                        worker_id, intent, parameters_json, depends_on_json,
                        status, task_id
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(step.step_id),
                        str(plan.plan_id),
                        step.order,
                        step.title,
                        step.description,
                        step.worker_id,
                        step.intent,
                        json.dumps(step.parameters),
                        json.dumps([str(d) for d in step.depends_on]),
                        step.status.value,
                        step.task_id,
                    ),
                )
        return plan

    def get_by_id(self, plan_id: UUID | str) -> ExecutionPlan | None:
        pid = str(plan_id)
        with self._db.transaction() as conn:
            row = conn.execute(
                "SELECT * FROM execution_plans WHERE plan_id = ?",
                (pid,),
            ).fetchone()
            if row is None:
                return None
            step_rows = conn.execute(
                "SELECT * FROM execution_plan_steps WHERE plan_id = ? ORDER BY step_order ASC",
                (pid,),
            ).fetchall()
        return self._row_to_plan(row, [self._row_to_step(sr) for sr in step_rows])

    def list_for_objective(self, objective_id: UUID | str) -> list[ExecutionPlan]:
        oid = str(objective_id)
        with self._db.transaction() as conn:
            plan_rows = conn.execute(
                "SELECT * FROM execution_plans WHERE objective_id = ? ORDER BY version DESC",
                (oid,),
            ).fetchall()
            plans: list[ExecutionPlan] = []
            for row in plan_rows:
                step_rows = conn.execute(
                    "SELECT * FROM execution_plan_steps WHERE plan_id = ? ORDER BY step_order ASC",
                    (row["plan_id"],),
                ).fetchall()
                plans.append(self._row_to_plan(row, [self._row_to_step(sr) for sr in step_rows]))
        return plans

    def update_validation(
        self,
        plan_id: UUID | str,
        status: PlanStatus,
        validation_errors: list[str],
        updated_at: datetime,
    ) -> ExecutionPlan:
        pid = str(plan_id)
        with self._db.transaction(immediate=True) as conn:
            cur = conn.execute(
                """
                UPDATE execution_plans
                SET status = ?, validation_errors_json = ?, updated_at = ?
                WHERE plan_id = ?
                """,
                (status.value, json.dumps(validation_errors), _dt_to_str(updated_at), pid),
            )
            if cur.rowcount == 0:
                raise PlanNotFoundError(f"ExecutionPlan not found: {pid}")
        loaded = self.get_by_id(pid)
        assert loaded is not None
        return loaded
