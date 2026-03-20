"""SQLite database layer for benchmark run storage."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from tokenize_cli.models import RunRecord, TokenUsage, ValidationResult


class Database:
    """SQLite-backed storage for benchmark runs."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                suite_name TEXT NOT NULL,
                task_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                lines_changed INTEGER NOT NULL,
                validation_results_json TEXT NOT NULL,
                phases_json TEXT NOT NULL,
                timestamp TEXT NOT NULL,
                duration_seconds REAL
            );

            CREATE INDEX IF NOT EXISTS idx_runs_suite ON runs(suite_name);
            CREATE INDEX IF NOT EXISTS idx_runs_tool ON runs(tool_name);
            CREATE INDEX IF NOT EXISTS idx_runs_suite_tool ON runs(suite_name, tool_name);
            """
        )
        self._conn.commit()

    def list_tables(self) -> list[str]:
        """List all tables in the database."""
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        return [row["name"] for row in cursor.fetchall()]

    def save_run(self, record: RunRecord) -> str:
        """Save a run record and return its assigned run_id."""
        run_id = record.run_id or str(uuid.uuid4())
        timestamp = record.timestamp or datetime.now(timezone.utc).isoformat()

        validation_json = json.dumps(
            [
                {
                    "check_name": v.check_name,
                    "passed": v.passed,
                    "exit_code": v.exit_code,
                    "stdout": v.stdout,
                    "stderr": v.stderr,
                }
                for v in record.validation_results
            ]
        )

        phases_json = json.dumps(
            {
                name: {
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                }
                for name, usage in record.phases.items()
            }
        )

        self._conn.execute(
            """
            INSERT INTO runs (run_id, suite_name, task_id, tool_name,
                              input_tokens, output_tokens, lines_changed,
                              validation_results_json, phases_json, timestamp,
                              duration_seconds)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                record.suite_name,
                record.task_id,
                record.tool_name,
                record.token_usage.input_tokens,
                record.token_usage.output_tokens,
                record.lines_changed,
                validation_json,
                phases_json,
                timestamp,
                record.duration_seconds,
            ),
        )
        self._conn.commit()
        return run_id

    def get_run(self, run_id: str) -> Optional[RunRecord]:
        """Retrieve a single run by ID, or None if not found."""
        cursor = self._conn.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_runs(
        self,
        suite_name: Optional[str] = None,
        tool_name: Optional[str] = None,
    ) -> list[RunRecord]:
        """List runs, optionally filtered by suite and/or tool."""
        conditions: list[str] = []
        params: list[str] = []

        if suite_name is not None:
            conditions.append("suite_name = ?")
            params.append(suite_name)
        if tool_name is not None:
            conditions.append("tool_name = ?")
            params.append(tool_name)

        query = "SELECT * FROM runs"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY timestamp DESC"

        cursor = self._conn.execute(query, params)
        return [self._row_to_record(row) for row in cursor.fetchall()]

    def delete_run(self, run_id: str) -> None:
        """Delete a run by ID."""
        self._conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        self._conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> RunRecord:
        """Convert a database row to a RunRecord."""
        validation_data = json.loads(row["validation_results_json"])
        validation_results = [
            ValidationResult(
                check_name=v["check_name"],
                passed=v["passed"],
                exit_code=v["exit_code"],
                stdout=v["stdout"],
                stderr=v["stderr"],
            )
            for v in validation_data
        ]

        phases_data = json.loads(row["phases_json"])
        phases = {
            name: TokenUsage(
                input_tokens=data["input_tokens"],
                output_tokens=data["output_tokens"],
            )
            for name, data in phases_data.items()
        }

        return RunRecord(
            run_id=row["run_id"],
            suite_name=row["suite_name"],
            task_id=row["task_id"],
            tool_name=row["tool_name"],
            token_usage=TokenUsage(
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
            ),
            lines_changed=row["lines_changed"],
            validation_results=validation_results,
            phases=phases,
            timestamp=row["timestamp"],
            duration_seconds=row["duration_seconds"],
        )

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __enter__(self) -> "Database":
        return self

    def __exit__(self, exc_type: type | None, exc_val: BaseException | None, exc_tb: object) -> None:
        self.close()
