"""SQLite database connection, migrations, and transaction management."""

from __future__ import annotations

import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


class Database:
    """Thread-safe SQLite database wrapper with WAL mode, foreign keys, and migrations."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = str(db_path)
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        # Keep a persistent connection for :memory: or per-instance serialized access.
        self._conn = self._open_connection()

    def _open_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(
            self._db_path,
            timeout=5.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        if self._db_path != ":memory:":
            conn.execute("PRAGMA journal_mode = WAL;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        return conn

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def transaction(self, immediate: bool = False) -> Iterator[sqlite3.Connection]:
        """Execute statements inside an explicit transaction; rolls back on error."""
        with self._lock:
            begin_stmt = "BEGIN IMMEDIATE" if immediate else "BEGIN"
            self._conn.execute(begin_stmt)
            try:
                yield self._conn
            except Exception:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    def migrate(self, migrations_dir: Path | None = None) -> list[str]:
        """Apply pending .sql migrations in order."""
        mdir = migrations_dir or (Path(__file__).parent / "migrations")
        applied: list[str] = []
        with self.transaction(immediate=True) as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TEXT NOT NULL DEFAULT (datetime('now'))
                )
                """
            )
            existing = {
                row["version"]
                for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
            }
            for sql_file in sorted(mdir.glob("*.sql")):
                version = sql_file.name
                if version in existing:
                    continue
                sql_script = sql_file.read_text(encoding="utf-8")
                # executescript issues an implicit COMMIT; execute statements individually
                # inside our transaction by splitting on ';' safely for DDL.
                for stmt in sql_script.split(";"):
                    cleaned = stmt.strip()
                    if cleaned:
                        conn.execute(cleaned)
                conn.execute(
                    "INSERT INTO schema_migrations (version) VALUES (?)",
                    (version,),
                )
                applied.append(version)
        return applied
