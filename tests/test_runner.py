# tests/test_runner.py
"""Tests for benchmark runner (methodology execution, validation, and line counting)."""

import subprocess
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from tokenize_cli.runner import (
    run_validation_checks,
    count_lines_changed,
    record_run,
    execute_methodology,
    ExecutionResult,
    build_judge_prompt,
    run_judge,
    get_git_diff,
    JudgeResult,
)
from tokenize_cli.models import (
    TaskDefinition,
    ValidationCheck,
    ValidationResult,
    TokenUsage,
    RunRecord,
    JudgeConfig,
    JudgeScores,
)


class TestRunValidationChecks:
    def test_all_checks_pass(self):
        checks = [
            ValidationCheck(name="test-a", command="echo ok", timeout_seconds=10),
            ValidationCheck(name="test-b", command="echo ok", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 2
        assert all(r.passed for r in results)
        assert all(r.exit_code == 0 for r in results)

    def test_failing_check(self):
        checks = [
            ValidationCheck(name="fail", command="exit 1", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 1
        assert results[0].passed is False
        assert results[0].exit_code == 1

    def test_mixed_results(self):
        checks = [
            ValidationCheck(name="pass", command="echo ok", timeout_seconds=10),
            ValidationCheck(name="fail", command="exit 1", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].passed is True
        assert results[1].passed is False

    def test_timeout_handling(self):
        checks = [
            ValidationCheck(name="slow", command="sleep 60", timeout_seconds=1),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 1
        assert results[0].passed is False

    def test_captures_stdout(self):
        checks = [
            ValidationCheck(name="output", command="echo hello", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert "hello" in results[0].stdout

    def test_captures_stderr(self):
        checks = [
            ValidationCheck(
                name="err",
                command="echo error >&2 && exit 1",
                timeout_seconds=10,
            ),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert "error" in results[0].stderr

    def test_runs_in_specified_cwd(self, tmp_path: Path):
        marker = tmp_path / "marker.txt"
        checks = [
            ValidationCheck(
                name="cwd-check",
                command=f"test -d {tmp_path}",
                timeout_seconds=10,
            ),
        ]
        results = run_validation_checks(checks, cwd=tmp_path)
        assert results[0].passed is True


class TestCountLinesChanged:
    def test_count_lines_in_diff(self, tmp_path: Path):
        """Test counting lines from a git diff."""
        # Set up a git repo with a change
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)

        # Initial commit
        (repo / "file.py").write_text("line1\nline2\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        # Store the initial commit as baseline
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo, capture_output=True, text=True,
        )
        baseline_sha = result.stdout.strip()

        # Make a change
        (repo / "file.py").write_text("line1\nline2\nline3\nline4\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add lines"], cwd=repo, capture_output=True)

        lines = count_lines_changed(repo, baseline_sha)
        assert lines == 2  # 2 lines added

    def test_count_zero_changes(self, tmp_path: Path):
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo, capture_output=True, text=True,
        )
        baseline_sha = result.stdout.strip()

        lines = count_lines_changed(repo, baseline_sha)
        assert lines == 0


class TestExecuteMethodology:
    def test_execute_returns_output_and_duration(self, tmp_path: Path):
        """Test that execute_methodology returns an ExecutionResult with output and timing."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="Do something",
            validation_checks=[],
            methodology_commands={"echo-tool": "echo 'hello from tool'"},
        )
        result = execute_methodology(
            task=task,
            methodology_name="echo-tool",
            cwd=tmp_path,
            timeout_seconds=10,
        )
        assert isinstance(result, ExecutionResult)
        assert "hello from tool" in result.output
        assert result.duration_seconds >= 0.0

    def test_execute_substitutes_spec_with_shell_quoting(self, tmp_path: Path):
        """Test that {spec} is replaced with shell-quoted spec (safe from injection)."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="implement feature X",
            validation_checks=[],
            methodology_commands={"echo-tool": "echo {spec}"},
        )
        result = execute_methodology(
            task=task,
            methodology_name="echo-tool",
            cwd=tmp_path,
            timeout_seconds=10,
        )
        assert "implement feature X" in result.output

    def test_execute_spec_with_shell_metacharacters(self, tmp_path: Path):
        """Test that specs with shell metacharacters are safely quoted."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="it's a $(dangerous) `spec` with $VAR",
            validation_checks=[],
            methodology_commands={"echo-tool": "echo {spec}"},
        )
        result = execute_methodology(
            task=task,
            methodology_name="echo-tool",
            cwd=tmp_path,
            timeout_seconds=10,
        )
        # The spec should appear literally, not be interpreted by the shell
        assert "$(dangerous)" in result.output
        assert "$VAR" in result.output

    def test_execute_raises_for_missing_methodology_command(self, tmp_path: Path):
        """Test error when task has no command for the requested methodology."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="Do something",
            validation_checks=[],
            methodology_commands={},
        )
        with pytest.raises(ValueError, match="No methodology command"):
            execute_methodology(
                task=task,
                methodology_name="nonexistent-tool",
                cwd=tmp_path,
                timeout_seconds=10,
            )

    def test_execute_timeout(self, tmp_path: Path):
        """Test that methodology execution respects timeout."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="Do something",
            validation_checks=[],
            methodology_commands={"slow-tool": "sleep 60"},
        )
        with pytest.raises(TimeoutError):
            execute_methodology(
                task=task,
                methodology_name="slow-tool",
                cwd=tmp_path,
                timeout_seconds=1,
            )

    def test_execute_captures_stderr_separately(self, tmp_path: Path):
        """Test that stdout and stderr are captured separately."""
        task = TaskDefinition(
            id="task-1",
            description="Test task",
            spec="Do something",
            validation_checks=[],
            methodology_commands={"err-tool": "echo 'stderr msg' >&2 && echo 'stdout msg'"},
        )
        result = execute_methodology(
            task=task,
            methodology_name="err-tool",
            cwd=tmp_path,
            timeout_seconds=10,
        )
        assert "stdout msg" in result.output
        assert "stderr msg" in result.stderr


class TestRecordRun:
    def test_creates_run_record(self):
        token_usage = TokenUsage(input_tokens=5000, output_tokens=3000)
        validation_results = [
            ValidationResult(
                check_name="tests", passed=True, exit_code=0, stdout="ok", stderr=""
            ),
        ]
        record = record_run(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=token_usage,
            lines_changed=25,
            validation_results=validation_results,
            phases={"planning": TokenUsage(input_tokens=2000, output_tokens=1000)},
        )
        assert isinstance(record, RunRecord)
        assert record.suite_name == "my-suite"
        assert record.task_id == "task-1"
        assert record.methodology_name == "claude-code"
        assert record.token_usage.total_tokens == 8000
        assert record.lines_changed == 25
        assert record.completion_score == 1.0


class TestBuildJudgePrompt:
    def test_contains_spec_and_diff(self):
        prompt = build_judge_prompt("Add a login endpoint", "diff --git a/app.py...")
        assert "Add a login endpoint" in prompt
        assert "diff --git a/app.py..." in prompt
        assert "completeness" in prompt
        assert "correctness" in prompt
        assert "code_quality" in prompt

    def test_prompt_is_string(self):
        prompt = build_judge_prompt("spec", "diff")
        assert isinstance(prompt, str)


class TestRunJudge:
    def test_successful_judge(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 8, \"correctness\": 9, \"code_quality\": 7}'",
            timeout_seconds=10,
        )
        # Note: the command ignores {prompt} and just echoes JSON
        result = run_judge(config, "spec", "diff")
        assert result.scores is not None
        assert result.warnings == []
        assert result.scores.completeness == 8.0
        assert result.scores.correctness == 9.0
        assert result.scores.code_quality == 7.0

    def test_judge_invalid_json(self):
        config = JudgeConfig(
            command_template="echo 'not json'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "invalid JSON" in result.warnings[0]

    def test_judge_nonzero_exit(self):
        config = JudgeConfig(
            command_template="exit 1",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1

    def test_judge_timeout(self):
        config = JudgeConfig(
            command_template="sleep 60",
            timeout_seconds=1,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "timed out" in result.warnings[0].lower()

    def test_judge_missing_fields(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 8}'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1

    def test_judge_score_out_of_range(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 15, \"correctness\": 9, \"code_quality\": 7}'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "outside 0-10 range" in result.warnings[0]


class TestGetGitDiff:
    def test_returns_diff_text(self, tmp_path: Path):
        """get_git_diff returns the diff between baseline and HEAD."""
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        baseline = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
        ).stdout.strip()
        (repo / "file.py").write_text("line1\nline2\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add line"], cwd=repo, capture_output=True)
        diff = get_git_diff(repo, baseline)
        assert "+line2" in diff

    def test_returns_empty_for_no_changes(self, tmp_path: Path):
        """get_git_diff returns empty string when HEAD matches baseline."""
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        baseline = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
        ).stdout.strip()
        diff = get_git_diff(repo, baseline)
        assert diff.strip() == ""


class TestRunValidationChecksWeight:
    def test_weight_propagated(self):
        checks = [
            ValidationCheck(name="heavy", command="echo ok", timeout_seconds=10, weight=3.0),
            ValidationCheck(name="light", command="echo ok", timeout_seconds=10, weight=1.0),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].weight == 3.0
        assert results[1].weight == 1.0

    def test_weight_propagated_on_timeout(self):
        checks = [
            ValidationCheck(name="slow", command="sleep 60", timeout_seconds=1, weight=5.0),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].weight == 5.0
        assert results[0].passed is False
