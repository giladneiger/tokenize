# tests/test_cli.py
"""Tests for CLI commands.

Uses shared fixtures from conftest.py: cli_runner, db_path, sample_suite_path.
"""

import json
import pytest
from pathlib import Path
from click.testing import CliRunner

from tokenize_cli.cli import main
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult


class TestSuiteValidate:
    def test_validate_valid_suite(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(main, ["suite", "validate", str(sample_suite_path)])
        assert result.exit_code == 0
        assert "valid" in result.output.lower() or "ok" in result.output.lower()

    def test_validate_nonexistent_suite(self, cli_runner: CliRunner):
        result = cli_runner.invoke(main, ["suite", "validate", "/nonexistent.yaml"])
        assert result.exit_code != 0

    def test_validate_invalid_suite(self, cli_runner: CliRunner, tmp_path: Path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("name: bad\n# missing fields")
        result = cli_runner.invoke(main, ["suite", "validate", str(bad)])
        assert result.exit_code != 0


class TestSuiteShow:
    def test_show_suite(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(main, ["suite", "show", str(sample_suite_path)])
        assert result.exit_code == 0
        assert "python-backend-suite" in result.output
        assert "add-health-endpoint" in result.output

    def test_show_suite_json(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(
            main, ["suite", "show", str(sample_suite_path), "--format", "json"]
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert parsed["name"] == "python-backend-suite"


class TestRunRecord:
    def test_record_run_from_log(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run by providing a log file with token usage."""
        db_path = tmp_path / "test.db"
        log_file = tmp_path / "session.log"
        log_file.write_text(
            "Some output\nTotal input tokens: 10,000\nTotal output tokens: 5,000\n"
        )

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "claude-code",
                "--log-file", str(log_file),
                "--lines-changed", "42",
            ],
        )
        assert result.exit_code == 0
        assert "recorded" in result.output.lower() or "saved" in result.output.lower()

        # Verify it was actually saved
        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].token_usage.input_tokens == 10_000

    def test_record_run_manual_tokens(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run by providing token counts directly."""
        db_path = tmp_path / "test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "8000",
                "--output-tokens", "4000",
                "--lines-changed", "30",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].token_usage.input_tokens == 8000
        assert runs[0].token_usage.output_tokens == 4000

    def test_record_run_with_validation_results(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run with manual validation result flags."""
        db_path = tmp_path / "test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "8000",
                "--output-tokens", "4000",
                "--lines-changed", "30",
                "--validation-result", "tests:pass",
                "--validation-result", "lint:fail",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert len(runs[0].validation_results) == 2
        assert runs[0].validation_results[0].passed is True
        assert runs[0].validation_results[1].passed is False
        assert runs[0].completion_score == pytest.approx(0.5)

    def test_record_with_judge_scores(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run with all three judge score flags."""
        db_path = tmp_path / "test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "test-method",
                "--input-tokens", "5000",
                "--output-tokens", "3000",
                "--lines-changed", "20",
                "--judge-completeness", "8.0",
                "--judge-correctness", "9.0",
                "--judge-code-quality", "7.5",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].judge_scores is not None
        assert runs[0].judge_scores.completeness == 8.0
        assert runs[0].judge_scores.correctness == 9.0
        assert runs[0].judge_scores.code_quality == 7.5

    def test_record_partial_judge_scores_rejected(self, cli_runner: CliRunner, tmp_path: Path):
        """Only providing some judge scores should fail."""
        db_path = tmp_path / "test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "test-method",
                "--input-tokens", "5000",
                "--output-tokens", "3000",
                "--lines-changed", "20",
                "--judge-completeness", "8.0",
            ],
        )
        assert result.exit_code != 0


class TestRunExecute:
    def test_execute_with_echo_methodology(self, cli_runner: CliRunner, tmp_path: Path):
        """Test the automated execute flow with a simple echo-based 'methodology'."""
        db_path = tmp_path / "test.db"
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A test task\n"
            "    spec: Do something\n"
            "    validation_checks:\n"
            "      - name: always-pass\n"
            "        command: 'true'\n"
            "        timeout_seconds: 10\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 5,000' && echo 'Total output tokens: 2,000'\"\n"
        )

        # Initialize a git repo so line counting works
        import subprocess
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "dummy.py").write_text("initial\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)

        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "task-1",
                "--methodology", "fake-tool",
                "--repo", str(tmp_path),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"
        assert "recorded" in result.output.lower() or "saved" in result.output.lower()

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].token_usage.input_tokens == 5_000
        assert runs[0].token_usage.output_tokens == 2_000
        # Validation should have run
        assert len(runs[0].validation_results) == 1
        assert runs[0].validation_results[0].passed is True

    def test_execute_without_judge_command(self, cli_runner: CliRunner, tmp_path: Path):
        """Verify execution works without --judge-command and judge_scores is None."""
        db_path = tmp_path / "test.db"
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A test task\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 5,000' && echo 'Total output tokens: 2,000'\"\n"
        )

        import subprocess
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "dummy.py").write_text("initial\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)

        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "task-1",
                "--methodology", "fake-tool",
                "--repo", str(tmp_path),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].judge_scores is None


class TestRunExecuteSuite:
    def test_execute_suite_runs_all_tasks(self, cli_runner: CliRunner, tmp_path: Path):
        """Test that execute-suite runs every task in the suite for a given methodology."""
        db_path = tmp_path / "test.db"
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: multi-task-suite\n"
            "description: Suite with multiple tasks\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-a\n"
            "    description: First task\n"
            "    spec: Do thing A\n"
            "    validation_checks:\n"
            "      - name: check-a\n"
            "        command: 'true'\n"
            "        timeout_seconds: 10\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 3,000' && echo 'Total output tokens: 1,000'\"\n"
            "  - id: task-b\n"
            "    description: Second task\n"
            "    spec: Do thing B\n"
            "    validation_checks:\n"
            "      - name: check-b\n"
            "        command: 'true'\n"
            "        timeout_seconds: 10\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 7,000' && echo 'Total output tokens: 4,000'\"\n"
        )

        # Initialize a git repo
        import subprocess
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "dummy.py").write_text("initial\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)

        result = cli_runner.invoke(
            main,
            [
                "run", "execute-suite",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--methodology", "fake-tool",
                "--repo", str(tmp_path),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 2
        task_ids = {r.task_id for r in runs}
        assert task_ids == {"task-a", "task-b"}

    def test_execute_suite_skips_tasks_without_methodology_command(self, cli_runner: CliRunner, tmp_path: Path):
        """Tasks without a command for the given methodology are skipped with a warning."""
        db_path = tmp_path / "test.db"
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: mixed-suite\n"
            "description: Suite with mixed methodology support\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-supported\n"
            "    description: Has methodology command\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 5,000' && echo 'Total output tokens: 2,000'\"\n"
            "  - id: task-unsupported\n"
            "    description: No methodology command for fake-tool\n"
            "    spec: Do something else\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      other-tool: \"echo hello\"\n"
        )

        import subprocess
        subprocess.run(["git", "init"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, capture_output=True)
        (tmp_path / "dummy.py").write_text("initial\n")
        subprocess.run(["git", "add", "."], cwd=tmp_path, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, capture_output=True)

        result = cli_runner.invoke(
            main,
            [
                "run", "execute-suite",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--methodology", "fake-tool",
                "--repo", str(tmp_path),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"
        assert "skipping" in result.output.lower() or "skip" in result.output.lower()

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].task_id == "task-supported"


class TestRunList:
    def _seed_runs(self, db_path: Path) -> None:
        db = Database(db_path)
        for i in range(3):
            db.save_run(
                RunRecord(
                    suite_name="suite-a",
                    task_id=f"task-{i}",
                    methodology_name="claude-code",
                    token_usage=TokenUsage(input_tokens=1000 * (i + 1), output_tokens=500 * (i + 1)),
                    lines_changed=10 * (i + 1),
                    validation_results=[],
                    phases={},
                )
            )

    def test_list_runs(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(main, ["run", "list", "--db", str(db_path)])
        assert result.exit_code == 0
        assert "task-0" in result.output
        assert "task-1" in result.output
        assert "task-2" in result.output

    def test_list_runs_filter_by_suite(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)
        db = Database(db_path)
        db.save_run(
            RunRecord(
                suite_name="suite-b",
                task_id="task-other",
                methodology_name="aider",
                token_usage=TokenUsage(input_tokens=5000, output_tokens=2000),
                lines_changed=20,
                validation_results=[],
                phases={},
            )
        )

        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--suite", "suite-a"]
        )
        assert result.exit_code == 0
        assert "task-0" in result.output
        assert "task-other" not in result.output

    def test_list_runs_json(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--format", "json"]
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert len(parsed) == 3


class TestReport:
    def _seed_runs(self, db_path: Path) -> None:
        db = Database(db_path)
        for i in range(3):
            db.save_run(
                RunRecord(
                    suite_name="suite-a",
                    task_id=f"task-{i}",
                    methodology_name="claude-code",
                    token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
                    lines_changed=100,
                    validation_results=[
                        ValidationResult(
                            check_name="tests",
                            passed=True,
                            exit_code=0,
                            stdout="ok",
                            stderr="",
                        ),
                    ],
                    phases={
                        "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
                        "implementation": TokenUsage(input_tokens=70_000, output_tokens=40_000),
                    },
                )
            )

    def test_report_for_methodology(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ],
        )
        assert result.exit_code == 0
        assert "claude-code" in result.output

    def test_report_json(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert parsed["methodology_name"] == "claude-code"
        assert parsed["scorecard"]["total_runs"] == 3

    def test_report_compare(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)
        # Add runs for a second methodology
        db = Database(db_path)
        db.save_run(
            RunRecord(
                suite_name="suite-a",
                task_id="task-0",
                methodology_name="aider",
                token_usage=TokenUsage(input_tokens=200_000, output_tokens=100_000),
                lines_changed=80,
                validation_results=[
                    ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="ok", stderr=""),
                ],
                phases={},
            )
        )

        result = cli_runner.invoke(
            main,
            [
                "report", "compare",
                "--db", str(db_path),
                "--methodologies", "claude-code,aider",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ],
        )
        assert result.exit_code == 0
        assert "claude-code" in result.output
        assert "aider" in result.output


class TestRunRecordBoundary:
    """Test Plan Tests 25: CLI run record rejects invalid input combinations."""

    def test_record_requires_token_source(self, cli_runner: CliRunner, tmp_path: Path):
        """Neither --log-file nor --input-tokens/--output-tokens provided."""
        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--lines-changed", "10",
            ],
        )
        assert result.exit_code != 0

    def test_record_rejects_partial_tokens(self, cli_runner: CliRunner, tmp_path: Path):
        """Only --input-tokens but not --output-tokens."""
        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "5000",
                "--lines-changed", "10",
            ],
        )
        assert result.exit_code != 0

    def test_record_rejects_bad_validation_result_format(self, cli_runner: CliRunner, tmp_path: Path):
        """--validation-result with no colon separator."""
        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "5000",
                "--output-tokens", "3000",
                "--lines-changed", "10",
                "--validation-result", "bad-format",
            ],
        )
        assert result.exit_code != 0

    def test_record_rejects_bad_phase_format(self, cli_runner: CliRunner, tmp_path: Path):
        """--phase with incorrect format (not name:input:output)."""
        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "5000",
                "--output-tokens", "3000",
                "--lines-changed", "10",
                "--phase", "bad-format",
            ],
        )
        assert result.exit_code != 0

    def test_record_rejects_non_numeric_phase_tokens(self, cli_runner: CliRunner, tmp_path: Path):
        """--phase with non-numeric token values."""
        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "5000",
                "--output-tokens", "3000",
                "--lines-changed", "10",
                "--phase", "planning:abc:def",
            ],
        )
        assert result.exit_code != 0
        # Should NOT be a raw ValueError — must be caught and wrapped
        assert not isinstance(result.exception, ValueError), \
            "ValueError should be caught and wrapped in click.ClickException"


class TestRunExecuteBoundary:
    """Test Plan Tests 26: CLI run execute rejects missing task ID and missing methodology."""

    def test_execute_rejects_nonexistent_task(self, cli_runner: CliRunner, tmp_path: Path):
        """--task with a task ID that doesn't exist in the suite."""
        import subprocess
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A task\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo hello\"\n"
        )
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "dummy.py").write_text("x\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "nonexistent-task",
                "--methodology", "fake-tool",
                "--repo", str(repo),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code != 0
        # Error goes to stderr when mix_stderr=False
        all_output = (result.output or "") + (result.stderr_bytes.decode() if result.stderr_bytes else "")
        assert "not found" in all_output.lower() or "nonexistent-task" in all_output.lower()

    def test_execute_rejects_missing_methodology_command(self, cli_runner: CliRunner, tmp_path: Path):
        """Task has no methodology_commands entry for the specified methodology."""
        import subprocess
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A task\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      other-tool: \"echo hello\"\n"
        )
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "dummy.py").write_text("x\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "task-1",
                "--methodology", "missing-tool",
                "--repo", str(repo),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code != 0

    def test_execute_handles_parse_error_gracefully(self, cli_runner: CliRunner, tmp_path: Path):
        """Methodology output that doesn't contain expected token lines produces clean error."""
        import subprocess
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A task\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      bad-tool: \"echo 'no token info here'\"\n"
        )
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "dummy.py").write_text("x\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "task-1",
                "--methodology", "bad-tool",
                "--repo", str(repo),
                "--parser", "claude-code",
            ],
        )
        # Should fail gracefully with ClickException, not raw ValueError
        assert result.exit_code != 0
        # result.exception should be SystemExit (from click.ClickException),
        # NOT a raw ValueError
        assert not isinstance(result.exception, ValueError), \
            "ValueError should be caught and wrapped in click.ClickException"

    def test_execute_handles_bad_phase_format(self, cli_runner: CliRunner, tmp_path: Path):
        """--phase with non-numeric values in run execute produces clean error."""
        import subprocess
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: test-suite\n"
            "description: Test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: task-1\n"
            "    description: A task\n"
            "    spec: Do something\n"
            "    validation_checks: []\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 5,000' && echo 'Total output tokens: 2,000'\"\n"
        )
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "dummy.py").write_text("x\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        db_path = tmp_path / "test.db"
        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "task-1",
                "--methodology", "fake-tool",
                "--repo", str(repo),
                "--parser", "claude-code",
                "--phase", "planning:abc:def",
            ],
        )
        assert result.exit_code != 0
        # Should NOT be a raw ValueError — must be caught and wrapped
        assert not isinstance(result.exception, ValueError), \
            "ValueError should be caught and wrapped in click.ClickException"


class TestReadOnlyCommandsDbPath:
    """Finding 6: Read-only commands should give clean errors when DB dir doesn't exist."""

    def test_run_list_nonexistent_db_dir(self, cli_runner: CliRunner, tmp_path: Path):
        """run list with a DB path in a non-existent directory gives a clean error."""
        db_path = tmp_path / "nonexistent" / "subdir" / "test.db"
        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path)]
        )
        # Should either succeed with empty results (if dir is created) or give a clean error
        # It should NOT crash with a raw OperationalError
        assert not isinstance(result.exception, Exception) or isinstance(result.exception, SystemExit)

    def test_report_scorecard_nonexistent_db_dir(self, cli_runner: CliRunner, tmp_path: Path):
        """report scorecard with a DB path in a non-existent directory gives a clean error."""
        db_path = tmp_path / "nonexistent" / "subdir" / "test.db"
        result = cli_runner.invoke(
            main, [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ]
        )
        assert not isinstance(result.exception, Exception) or isinstance(result.exception, SystemExit)

    def test_report_compare_nonexistent_db_dir(self, cli_runner: CliRunner, tmp_path: Path):
        """report compare with a DB path in a non-existent directory gives a clean error."""
        db_path = tmp_path / "nonexistent" / "subdir" / "test.db"
        result = cli_runner.invoke(
            main, [
                "report", "compare",
                "--db", str(db_path),
                "--methodologies", "claude-code,aider",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ]
        )
        assert not isinstance(result.exception, Exception) or isinstance(result.exception, SystemExit)


class TestParsers:
    def test_list_parsers(self, cli_runner: CliRunner):
        result = cli_runner.invoke(main, ["parsers", "list"])
        assert result.exit_code == 0
        assert "claude-code" in result.output
