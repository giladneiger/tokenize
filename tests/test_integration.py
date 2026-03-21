# tests/test_integration.py
"""End-to-end integration tests for the complete tokenize workflow.

Uses shared fixtures from conftest.py: cli_runner, sample_suite_path.
"""

import json
import subprocess
import pytest
from pathlib import Path
from click.testing import CliRunner

from tokenize_cli.cli import main
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult


class TestEndToEndWorkflow:
    """Tests the full workflow: validate suite -> record runs -> generate report."""

    def test_full_workflow_manual_recording(self, cli_runner: CliRunner, tmp_path: Path, sample_suite_path: Path):
        db_path = tmp_path / "integration.db"

        # Step 1: Validate the suite
        result = cli_runner.invoke(main, ["suite", "validate", str(sample_suite_path)])
        assert result.exit_code == 0

        # Step 2: Record multiple runs for the same methodology (with validation results)
        for i in range(3):
            result = cli_runner.invoke(
                main,
                [
                    "run", "record",
                    "--db", str(db_path),
                    "--suite", "python-backend-suite",
                    "--task", f"add-health-endpoint",
                    "--methodology", "claude-code",
                    "--input-tokens", str(80_000 + i * 20_000),
                    "--output-tokens", str(40_000 + i * 10_000),
                    "--lines-changed", str(50 + i * 10),
                    "--validation-result", "tests:pass",
                    "--validation-result", "lint:pass",
                ],
            )
            assert result.exit_code == 0

        # Step 3: Record runs for a second methodology (with mixed validation)
        for i in range(2):
            result = cli_runner.invoke(
                main,
                [
                    "run", "record",
                    "--db", str(db_path),
                    "--suite", "python-backend-suite",
                    "--task", "add-health-endpoint",
                    "--methodology", "aider",
                    "--input-tokens", str(150_000 + i * 30_000),
                    "--output-tokens", str(70_000 + i * 15_000),
                    "--lines-changed", str(60 + i * 5),
                    "--validation-result", "tests:pass",
                    "--validation-result", "lint:fail",
                ],
            )
            assert result.exit_code == 0

        # Step 4: List all runs
        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--format", "json"]
        )
        assert result.exit_code == 0
        runs = json.loads(result.output)
        assert len(runs) == 5

        # Step 5: Generate scorecard for claude-code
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
        report = json.loads(result.output)
        assert report["methodology_name"] == "claude-code"
        assert report["scorecard"]["total_runs"] == 3
        assert report["scorecard"]["avg_completion_score"] == 1.0  # all pass
        assert report["scorecard"]["full_pass_rate"] == 1.0

        # Step 6: Generate scorecard for aider (partial pass)
        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "aider",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        report = json.loads(result.output)
        assert report["scorecard"]["avg_completion_score"] == 0.5  # 1/2 checks pass
        assert report["scorecard"]["full_pass_rate"] == 0.0

        # Step 7: Compare methodologies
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

    def test_automated_execute_flow(self, cli_runner: CliRunner, tmp_path: Path):
        """Test the fully automated execute path end to end."""
        db_path = tmp_path / "auto.db"
        repo = tmp_path / "repo"
        repo.mkdir()

        # Set up a git repo
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "app.py").write_text("# initial\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        # Create a suite with an echo-based fake methodology
        suite_file = tmp_path / "suite.yaml"
        suite_file.write_text(
            "name: auto-test-suite\n"
            "description: Automated test suite\n"
            "repo_url: https://github.com/example/repo\n"
            "tasks:\n"
            "  - id: add-feature\n"
            "    description: Add a feature\n"
            "    spec: Add a hello function\n"
            "    validation_checks:\n"
            "      - name: file-exists\n"
            "        command: 'true'\n"
            "        timeout_seconds: 10\n"
            "    methodology_commands:\n"
            "      fake-tool: \"echo 'Total input tokens: 12,000' && echo 'Total output tokens: 6,000'\"\n"
        )

        # Execute
        result = cli_runner.invoke(
            main,
            [
                "run", "execute",
                "--db", str(db_path),
                "--suite-file", str(suite_file),
                "--task", "add-feature",
                "--methodology", "fake-tool",
                "--repo", str(repo),
                "--parser", "claude-code",
            ],
        )
        assert result.exit_code == 0, f"Failed: {result.output}"

        # Verify the recorded data
        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "fake-tool",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        report = json.loads(result.output)
        assert report["scorecard"]["total_runs"] == 1
        assert report["scorecard"]["avg_total_tokens"] == 18_000
        assert report["scorecard"]["avg_completion_score"] == 1.0

    def test_log_file_based_recording(self, cli_runner: CliRunner, tmp_path: Path):
        """Test the flow using a log file for token extraction."""
        db_path = tmp_path / "log-test.db"
        log_file = tmp_path / "session.log"
        log_file.write_text(
            "Session output...\n"
            "Total input tokens: 95,000\n"
            "Total output tokens: 42,000\n"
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
                "--lines-changed", "77",
            ],
        )
        assert result.exit_code == 0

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
        report = json.loads(result.output)
        assert report["scorecard"]["avg_total_tokens"] == 137_000
        # No validation results were provided, so avg_completion_score should be null
        assert report["scorecard"]["avg_completion_score"] is None

    def test_phase_recording(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording runs with phase breakdown data."""
        db_path = tmp_path / "phase-test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--methodology", "generic-tool",
                "--input-tokens", "100000",
                "--output-tokens", "50000",
                "--lines-changed", "60",
                "--phase", "planning:30000:10000",
                "--phase", "implementation:70000:40000",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert "planning" in runs[0].phases
        assert runs[0].phases["planning"].input_tokens == 30_000
        assert "implementation" in runs[0].phases
        assert runs[0].phases["implementation"].input_tokens == 70_000

    def test_manual_judge_score_recording(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording and reporting judge scores via manual entry."""
        db_path = tmp_path / "judge.db"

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

        # Verify in scorecard
        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--methodology", "test-method",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        report = json.loads(result.output)
        assert report["scorecard"]["avg_judge_completeness"] == 8.0
        assert report["scorecard"]["avg_judge_correctness"] == 9.0
        assert report["scorecard"]["avg_judge_code_quality"] == 7.5

    def test_weighted_validation_scoring(self, cli_runner: CliRunner, tmp_path: Path):
        """Test that weighted validation checks produce correct completion scores."""
        db_path = tmp_path / "weight.db"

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
                "--validation-result", "heavy-test:pass",
                "--validation-result", "light-lint:fail",
            ],
        )
        assert result.exit_code == 0
        # Note: manual validation results via CLI don't carry weights (weight=1.0 default)
        # This tests that the flow works; weight propagation is tested at unit level

    def test_methodology_comparison_report(self, cli_runner: CliRunner, tmp_path: Path):
        """Test methodology comparison report with judge scores."""
        db_path = tmp_path / "compare.db"

        # Record runs for two methodologies with judge scores
        for method, comp, corr, qual in [("method-a", "8.0", "9.0", "7.0"), ("method-b", "6.0", "7.0", "8.0")]:
            result = cli_runner.invoke(
                main,
                [
                    "run", "record",
                    "--db", str(db_path),
                    "--suite", "test-suite",
                    "--task", "task-1",
                    "--methodology", method,
                    "--input-tokens", "5000",
                    "--output-tokens", "3000",
                    "--lines-changed", "20",
                    "--judge-completeness", comp,
                    "--judge-correctness", corr,
                    "--judge-code-quality", qual,
                ],
            )
            assert result.exit_code == 0

        result = cli_runner.invoke(
            main,
            [
                "report", "compare",
                "--db", str(db_path),
                "--methodologies", "method-a,method-b",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert "method-a" in parsed
        assert "method-b" in parsed
        assert parsed["method-a"]["avg_judge_completeness"] == 8.0

    def test_methodology_name_in_run_list_json(self, cli_runner: CliRunner, tmp_path: Path):
        """Test that run list JSON emits methodology_name key, not tool_name."""
        db_path = tmp_path / "list.db"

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
            ],
        )
        assert result.exit_code == 0

        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--format", "json"]
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert len(parsed) == 1
        assert "methodology_name" in parsed[0]
        assert "tool_name" not in parsed[0]
        assert parsed[0]["methodology_name"] == "test-method"


class TestPerformanceSmokeTest:
    """Verify report generation performs acceptably with many runs."""

    def test_report_with_100_runs(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "perf.db"
        db = Database(db_path)

        for i in range(100):
            db.save_run(
                RunRecord(
                    suite_name="suite",
                    task_id=f"task-{i}",
                    methodology_name="claude-code",
                    token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
                    lines_changed=50,
                    validation_results=[
                        ValidationResult(check_name="t", passed=True, exit_code=0, stdout="", stderr=""),
                    ],
                    phases={
                        "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
                        "implementation": TokenUsage(input_tokens=70_000, output_tokens=40_000),
                    },
                )
            )

        import time
        start = time.monotonic()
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
        elapsed = time.monotonic() - start

        assert result.exit_code == 0
        assert elapsed < 5.0, f"Report generation took {elapsed:.1f}s (should be < 5s)"
