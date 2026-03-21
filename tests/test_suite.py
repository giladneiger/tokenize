# tests/test_suite.py
"""Tests for suite loading and validation."""

import pytest
from pathlib import Path
from tokenize_cli.suite import load_suite, validate_suite, SuiteLoadError
from tokenize_cli.models import SuiteDefinition

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestLoadSuite:
    def test_load_valid_suite(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        assert isinstance(suite, SuiteDefinition)
        assert suite.name == "python-backend-suite"
        assert suite.description == "Backend coding tasks for Python APIs"
        assert suite.repo_url == "https://github.com/example/backend-repo"
        assert len(suite.tasks) == 2

    def test_load_task_details(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        task = suite.tasks[0]
        assert task.id == "add-health-endpoint"
        assert task.description == "Add a /health GET endpoint that returns 200"
        assert "Flask" in task.spec
        assert len(task.validation_checks) == 2
        assert task.validation_checks[0].name == "unit-tests"
        assert task.validation_checks[0].timeout_seconds == 60
        assert task.validation_checks[1].name == "build"
        assert task.validation_checks[1].timeout_seconds == 300  # default

    def test_load_methodology_commands(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        task = suite.tasks[0]
        assert "claude-code" in task.methodology_commands
        assert "aider" in task.methodology_commands
        assert "claude" in task.methodology_commands["claude-code"]

    def test_load_task_without_methodology_commands(self):
        """Tasks without methodology_commands should have empty dict."""
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        # The second task has methodology_commands too, but this tests the default behavior
        # for tasks that don't specify them — tested via a direct model check
        from tokenize_cli.models import TaskDefinition, ValidationCheck
        task = TaskDefinition(
            id="t", description="d", spec="s", validation_checks=[]
        )
        assert task.methodology_commands == {}

    def test_load_nonexistent_file(self):
        with pytest.raises(SuiteLoadError, match="not found"):
            load_suite(Path("/nonexistent/suite.yaml"))

    def test_load_invalid_yaml(self, tmp_path: Path):
        bad_file = tmp_path / "bad.yaml"
        bad_file.write_text(": : : invalid yaml [")
        with pytest.raises(SuiteLoadError, match="[Pp]arse"):
            load_suite(bad_file)

    def test_load_validation_check_weight(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        task = suite.tasks[0]
        assert task.validation_checks[0].weight == 3.0
        assert task.validation_checks[1].weight == 1.0  # default

    def test_load_rejects_negative_weight(self, tmp_path: Path):
        yaml_file = tmp_path / "neg_weight.yaml"
        yaml_file.write_text(
            "name: test\n"
            "description: test\n"
            "repo_url: https://example.com\n"
            "tasks:\n"
            "  - id: t1\n"
            "    description: d\n"
            "    spec: s\n"
            "    validation_checks:\n"
            "      - name: check\n"
            "        command: echo ok\n"
            "        weight: -1.0\n"
        )
        with pytest.raises(SuiteLoadError, match="negative"):
            load_suite(yaml_file)

    def test_load_weight_zero_allowed(self, tmp_path: Path):
        yaml_file = tmp_path / "zero_weight.yaml"
        yaml_file.write_text(
            "name: test\n"
            "description: test\n"
            "repo_url: https://example.com\n"
            "tasks:\n"
            "  - id: t1\n"
            "    description: d\n"
            "    spec: s\n"
            "    validation_checks:\n"
            "      - name: check\n"
            "        command: echo ok\n"
            "        weight: 0.0\n"
        )
        suite = load_suite(yaml_file)
        assert suite.tasks[0].validation_checks[0].weight == 0.0


class TestValidateSuite:
    def test_validate_valid_suite(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        errors = validate_suite(suite)
        assert errors == []

    def test_validate_missing_description(self):
        with pytest.raises(SuiteLoadError):
            load_suite(FIXTURES_DIR / "invalid_suite.yaml")

    def test_validate_empty_name(self):
        suite = SuiteDefinition(
            name="",
            description="A suite",
            repo_url="https://github.com/example/repo",
            tasks=[],
        )
        errors = validate_suite(suite)
        assert any("name" in e.lower() for e in errors)

    def test_validate_empty_tasks(self):
        suite = SuiteDefinition(
            name="empty-suite",
            description="A suite with no tasks",
            repo_url="https://github.com/example/repo",
            tasks=[],
        )
        errors = validate_suite(suite)
        assert any("task" in e.lower() for e in errors)

    def test_validate_task_missing_command(self):
        from tokenize_cli.models import TaskDefinition, ValidationCheck
        suite = SuiteDefinition(
            name="suite",
            description="A suite",
            repo_url="https://github.com/example/repo",
            tasks=[
                TaskDefinition(
                    id="task-1",
                    description="A task",
                    spec="Do something",
                    validation_checks=[
                        ValidationCheck(name="check", command=""),
                    ],
                ),
            ],
        )
        errors = validate_suite(suite)
        assert any("command" in e.lower() for e in errors)
