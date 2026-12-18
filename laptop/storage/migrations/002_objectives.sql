-- MotoPilot M2: Persistent Objectives and Objective-Task associations

CREATE TABLE IF NOT EXISTS objectives (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    description TEXT,
    status TEXT NOT NULL,
    priority TEXT NOT NULL,
    progress INTEGER NOT NULL DEFAULT 0,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    cancelled_at TEXT,
    failure_reason TEXT
);

CREATE TABLE IF NOT EXISTS objective_tasks (
    objective_id TEXT NOT NULL REFERENCES objectives(id) ON DELETE CASCADE,
    task_id TEXT NOT NULL REFERENCES tasks(task_id) ON DELETE CASCADE,
    task_order INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (objective_id, task_id)
);

CREATE INDEX IF NOT EXISTS idx_objectives_status ON objectives(status);
CREATE INDEX IF NOT EXISTS idx_objectives_priority ON objectives(priority);
CREATE INDEX IF NOT EXISTS idx_objective_tasks_task_id ON objective_tasks(task_id);
