# tests/test_db.py
"""Tests for SQLite database layer.

Uses the shared `db` fixture from conftest.py.
"""

import json
import pytest
from pathlib import Path
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult, JudgeScores


class TestDatabaseInit:
    def test_creates_db_file(self, tmp_path: Path):
        db_path = tmp_path / "test.db"
        assert not db_path.exists()
        Database(db_path)
        assert db_path.exists()

    def test_creates_tables(self, db: Database):
        tables = db.list_tables()
        assert "runs" in tables

    def test_idempotent_init(self, tmp_path: Path):
        db_path = tmp_path / "test.db"
        Database(db_path)
        Database(db_path)  # Should not raise

    def test_context_manager_closes_connection(self, tmp_path: Path):
        """Database supports context manager protocol for proper resource cleanup."""
        db_path = tmp_path / "test.db"
        with Database(db_path) as db:
            tables = db.list_tables()
            assert "runs" in tables
        # After exiting context, connection should be closed
        # Verify by trying to use the closed connection
        with pytest.raises(Exception):
            db.list_tables()


class TestSaveAndLoadRun:
    def _make_record(self, **overrides) -> RunRecord:
        defaults = dict(
            suite_name="test-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=10000, output_tokens=5000),
            lines_changed=50,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
                ValidationResult(check_name="lint", passed=False, exit_code=1, stdout="", stderr="error"),
            ],
            phases={"planning": TokenUsage(input_tokens=4000, output_tokens=2000),
                     "implementation": TokenUsage(input_tokens=6000, output_tokens=3000)},
        )
        defaults.update(overrides)
        return RunRecord(**defaults)

    def test_save_and_load_roundtrip(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        assert run_id is not None

        loaded = db.get_run(run_id)
        assert loaded is not None
        assert loaded.suite_name == "test-suite"
        assert loaded.task_id == "task-1"
        assert loaded.methodology_name == "claude-code"
        assert loaded.token_usage.input_tokens == 10000
        assert loaded.token_usage.output_tokens == 5000
        assert loaded.lines_changed == 50
        assert len(loaded.validation_results) == 2
        assert loaded.validation_results[0].passed is True
        assert loaded.validation_results[1].passed is False
        assert loaded.phases["planning"].input_tokens == 4000

    def test_save_assigns_run_id(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        assert run_id is not None
        assert len(run_id) > 0

    def test_save_assigns_timestamp(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.timestamp is not None

    def test_save_and_load_duration(self, db: Database):
        record = self._make_record(duration_seconds=42.5)
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.duration_seconds == pytest.approx(42.5)

    def test_save_and_load_no_duration(self, db: Database):
        record = self._make_record()  # duration_seconds defaults to None
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.duration_seconds is None

    def test_get_nonexistent_run(self, db: Database):
        loaded = db.get_run("nonexistent-id")
        assert loaded is None

    def test_save_and_load_judge_scores(self, db: Database):
        record = self._make_record(
            judge_scores=JudgeScores(completeness=8.0, correctness=9.0, code_quality=7.5)
        )
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.judge_scores is not None
        assert loaded.judge_scores.completeness == 8.0
        assert loaded.judge_scores.correctness == 9.0
        assert loaded.judge_scores.code_quality == 7.5

    def test_save_and_load_no_judge_scores(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.judge_scores is None

    def test_save_and_load_validation_weight(self, db: Database):
        record = self._make_record(
            validation_results=[
                ValidationResult(check_name="heavy", passed=True, exit_code=0,
                                stdout="", stderr="", weight=3.0),
            ]
        )
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.validation_results[0].weight == 3.0


class TestQueryRuns:
    def _make_record(self, **overrides) -> RunRecord:
        defaults = dict(
            suite_name="test-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=10000, output_tokens=5000),
            lines_changed=50,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
            ],
            phases={},
        )
        defaults.update(overrides)
        return RunRecord(**defaults)

    def test_list_runs_by_suite(self, db: Database):
        db.save_run(self._make_record(suite_name="suite-a", task_id="t1"))
        db.save_run(self._make_record(suite_name="suite-a", task_id="t2"))
        db.save_run(self._make_record(suite_name="suite-b", task_id="t1"))

        runs_a = db.list_runs(suite_name="suite-a")
        assert len(runs_a) == 2

        runs_b = db.list_runs(suite_name="suite-b")
        assert len(runs_b) == 1

    def test_list_runs_by_methodology(self, db: Database):
        db.save_run(self._make_record(methodology_name="claude-code"))
        db.save_run(self._make_record(methodology_name="aider"))
        db.save_run(self._make_record(methodology_name="claude-code"))

        runs = db.list_runs(methodology_name="claude-code")
        assert len(runs) == 2

    def test_list_runs_by_suite_and_methodology(self, db: Database):
        db.save_run(self._make_record(suite_name="s1", methodology_name="claude-code"))
        db.save_run(self._make_record(suite_name="s1", methodology_name="aider"))
        db.save_run(self._make_record(suite_name="s2", methodology_name="claude-code"))

        runs = db.list_runs(suite_name="s1", methodology_name="claude-code")
        assert len(runs) == 1

    def test_list_all_runs(self, db: Database):
        db.save_run(self._make_record(task_id="t1"))
        db.save_run(self._make_record(task_id="t2"))
        db.save_run(self._make_record(task_id="t3"))

        runs = db.list_runs()
        assert len(runs) == 3

    def test_delete_run(self, db: Database):
        run_id = db.save_run(self._make_record())
        assert db.get_run(run_id) is not None
        db.delete_run(run_id)
        assert db.get_run(run_id) is None
