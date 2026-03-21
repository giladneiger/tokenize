# tests/test_models.py
"""Tests for core data models."""

import pytest
from tokenize_cli.models import (
    TokenUsage,
    TaskDefinition,
    ValidationCheck,
    SuiteDefinition,
    RunRecord,
    ValidationResult,
    JudgeScores,
)


class TestTokenUsage:
    def test_total_tokens(self):
        usage = TokenUsage(input_tokens=1000, output_tokens=500)
        assert usage.total_tokens == 1500

    def test_zero_tokens(self):
        usage = TokenUsage(input_tokens=0, output_tokens=0)
        assert usage.total_tokens == 0

    def test_cost_calculation_with_pricing(self):
        usage = TokenUsage(input_tokens=1_000_000, output_tokens=500_000)
        # $3/MTok input, $15/MTok output for Claude Sonnet
        cost = usage.cost(input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == pytest.approx(10.5)  # 3.0 + 7.5

    def test_cost_zero_tokens(self):
        usage = TokenUsage(input_tokens=0, output_tokens=0)
        cost = usage.cost(input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == 0.0


class TestValidationCheck:
    def test_creation(self):
        check = ValidationCheck(
            name="unit-tests",
            command="pytest tests/ -v",
            timeout_seconds=60,
        )
        assert check.name == "unit-tests"
        assert check.command == "pytest tests/ -v"
        assert check.timeout_seconds == 60

    def test_default_timeout(self):
        check = ValidationCheck(name="build", command="make build")
        assert check.timeout_seconds == 300

    def test_weight_default(self):
        check = ValidationCheck(name="test", command="echo ok")
        assert check.weight == 1.0

    def test_weight_custom(self):
        check = ValidationCheck(name="test", command="echo ok", weight=3.0)
        assert check.weight == 3.0

    def test_weight_zero(self):
        check = ValidationCheck(name="test", command="echo ok", weight=0.0)
        assert check.weight == 0.0


class TestTaskDefinition:
    def test_creation(self):
        task = TaskDefinition(
            id="add-login-endpoint",
            description="Add a /login POST endpoint with JWT auth",
            spec="Implement a login endpoint that accepts username/password and returns a JWT.",
            validation_checks=[
                ValidationCheck(name="tests", command="pytest tests/test_login.py"),
            ],
        )
        assert task.id == "add-login-endpoint"
        assert len(task.validation_checks) == 1

    def test_empty_validation_checks(self):
        task = TaskDefinition(
            id="simple-task",
            description="A task with no checks",
            spec="Do something",
            validation_checks=[],
        )
        assert task.validation_checks == []

    def test_methodology_command(self):
        task = TaskDefinition(
            id="task-1",
            description="A task",
            spec="Do something",
            validation_checks=[],
            methodology_commands={"claude-code": "claude -p {spec} --output-format text"},
        )
        assert task.methodology_commands["claude-code"] == "claude -p {spec} --output-format text"

    def test_methodology_commands_default_empty(self):
        task = TaskDefinition(
            id="task-1",
            description="A task",
            spec="Do something",
            validation_checks=[],
        )
        assert task.methodology_commands == {}


class TestSuiteDefinition:
    def test_creation(self):
        suite = SuiteDefinition(
            name="python-backend-suite",
            description="Backend coding tasks for Python APIs",
            repo_url="https://github.com/example/repo",
            tasks=[
                TaskDefinition(
                    id="task-1",
                    description="Task 1",
                    spec="Do thing 1",
                    validation_checks=[],
                ),
            ],
        )
        assert suite.name == "python-backend-suite"
        assert len(suite.tasks) == 1

    def test_task_ids_must_be_unique(self):
        with pytest.raises(ValueError, match="Duplicate task IDs"):
            SuiteDefinition(
                name="bad-suite",
                description="Has duplicates",
                repo_url="https://github.com/example/repo",
                tasks=[
                    TaskDefinition(id="dup", description="A", spec="A", validation_checks=[]),
                    TaskDefinition(id="dup", description="B", spec="B", validation_checks=[]),
                ],
            )


class TestValidationResult:
    def test_passed(self):
        result = ValidationResult(
            check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""
        )
        assert result.passed is True

    def test_failed(self):
        result = ValidationResult(
            check_name="tests", passed=False, exit_code=1, stdout="", stderr="FAIL"
        )
        assert result.passed is False


class TestRunRecord:
    def test_creation(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=5000, output_tokens=3000),
            lines_changed=42,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
            ],
            phases={"planning": TokenUsage(input_tokens=2000, output_tokens=1000),
                     "implementation": TokenUsage(input_tokens=3000, output_tokens=2000)},
        )
        assert record.suite_name == "my-suite"
        assert record.token_usage.total_tokens == 8000
        assert record.lines_changed == 42
        assert record.completion_score == 1.0

    def test_completion_score_partial(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0, stdout="", stderr=""),
                ValidationResult(check_name="b", passed=False, exit_code=1, stdout="", stderr=""),
                ValidationResult(check_name="c", passed=True, exit_code=0, stdout="", stderr=""),
            ],
            phases={},
        )
        assert record.completion_score == pytest.approx(2 / 3)

    def test_completion_score_no_checks(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
        )
        assert record.completion_score is None

    def test_duration_seconds(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
            duration_seconds=45.2,
        )
        assert record.duration_seconds == 45.2

    def test_duration_seconds_default_none(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
        )
        assert record.duration_seconds is None

    def test_completion_score_weighted(self):
        """Weighted checks: heavy check passes, light check fails."""
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0,
                                stdout="", stderr="", weight=3.0),
                ValidationResult(check_name="lint", passed=False, exit_code=1,
                                stdout="", stderr="", weight=1.0),
            ],
            phases={},
        )
        # 3.0 / (3.0 + 1.0) = 0.75
        assert record.completion_score == pytest.approx(0.75)

    def test_completion_score_all_zero_weights(self):
        """All-zero weights -> None (unmeasurable)."""
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0,
                                stdout="", stderr="", weight=0.0),
                ValidationResult(check_name="b", passed=False, exit_code=1,
                                stdout="", stderr="", weight=0.0),
            ],
            phases={},
        )
        assert record.completion_score is None

    def test_judge_scores(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
            judge_scores=JudgeScores(completeness=8.0, correctness=9.0, code_quality=7.5),
        )
        assert record.judge_scores.completeness == 8.0
        assert record.judge_scores.correctness == 9.0
        assert record.judge_scores.code_quality == 7.5

    def test_judge_scores_default_none(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
        )
        assert record.judge_scores is None
