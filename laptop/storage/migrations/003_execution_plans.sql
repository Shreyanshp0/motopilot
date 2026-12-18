-- MotoPilot M3.1: Persistent Execution Plans and Plan Steps

CREATE TABLE IF NOT EXISTS execution_plans (
    plan_id TEXT PRIMARY KEY,
    objective_id TEXT NOT NULL REFERENCES objectives(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    status TEXT NOT NULL,
    reasoning_summary TEXT,
    validation_errors_json TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (objective_id, version)
);

CREATE TABLE IF NOT EXISTS execution_plan_steps (
    step_id TEXT PRIMARY KEY,
    plan_id TEXT NOT NULL REFERENCES execution_plans(plan_id) ON DELETE CASCADE,
    step_order INTEGER NOT NULL,
    title TEXT NOT NULL,
    description TEXT NOT NULL,
    worker_id TEXT NOT NULL,
    intent TEXT NOT NULL,
    parameters_json TEXT NOT NULL DEFAULT '{}',
    depends_on_json TEXT NOT NULL DEFAULT '[]',
    status TEXT NOT NULL,
    task_id TEXT,
    UNIQUE (plan_id, step_order)
);

CREATE INDEX IF NOT EXISTS idx_plans_objective_id ON execution_plans(objective_id);
CREATE INDEX IF NOT EXISTS idx_plans_status ON execution_plans(status);
CREATE INDEX IF NOT EXISTS idx_plan_steps_plan_id ON execution_plan_steps(plan_id);
