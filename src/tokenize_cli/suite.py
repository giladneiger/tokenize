"""Suite loading and validation from YAML files."""

from __future__ import annotations

from pathlib import Path

import yaml

from tokenize_cli.models import (
    SuiteDefinition,
    TaskDefinition,
    ValidationCheck,
)


class SuiteLoadError(Exception):
    """Raised when a suite file cannot be loaded or is invalid."""


def load_suite(path: Path) -> SuiteDefinition:
    """Load a benchmark suite from a YAML file.

    Args:
        path: Path to the YAML suite definition file.

    Returns:
        A validated SuiteDefinition.

    Raises:
        SuiteLoadError: If the file doesn't exist, can't be parsed,
            or has structural issues.
    """
    if not path.exists():
        raise SuiteLoadError(f"Suite file not found: {path}")

    try:
        raw = yaml.safe_load(path.read_text())
    except yaml.YAMLError as e:
        raise SuiteLoadError(f"Failed to parse YAML: {e}") from e

    if not isinstance(raw, dict):
        raise SuiteLoadError("Suite file must be a YAML mapping at the top level")

    # Validate required top-level fields
    for field in ("name", "description", "repo_url", "tasks"):
        if field not in raw:
            raise SuiteLoadError(f"Missing required field: '{field}'")

    if not isinstance(raw["tasks"], list):
        raise SuiteLoadError("'tasks' must be a list")

    tasks: list[TaskDefinition] = []
    for i, task_raw in enumerate(raw["tasks"]):
        if not isinstance(task_raw, dict):
            raise SuiteLoadError(f"Task {i} must be a mapping")

        for field in ("id", "description", "spec"):
            if field not in task_raw:
                raise SuiteLoadError(f"Task {i} missing required field: '{field}'")

        checks: list[ValidationCheck] = []
        for j, check_raw in enumerate(task_raw.get("validation_checks", [])):
            if not isinstance(check_raw, dict):
                raise SuiteLoadError(f"Task {i}, check {j} must be a mapping")
            if "name" not in check_raw or "command" not in check_raw:
                raise SuiteLoadError(
                    f"Task {i}, check {j} missing 'name' or 'command'"
                )
            weight = check_raw.get("weight", 1.0)
            if not isinstance(weight, (int, float)):
                raise SuiteLoadError(
                    f"Task {i}, check {j} 'weight' must be a number"
                )
            if weight < 0:
                raise SuiteLoadError(
                    f"Task {i}, check {j} 'weight' must not be negative (got {weight})"
                )
            checks.append(
                ValidationCheck(
                    name=check_raw["name"],
                    command=check_raw["command"],
                    timeout_seconds=check_raw.get("timeout_seconds", 300),
                    weight=float(weight),
                )
            )

        # Parse methodology_commands — optional mapping of methodology_name -> shell command
        methodology_commands: dict[str, str] = {}
        if "methodology_commands" in task_raw:
            raw_mc = task_raw["methodology_commands"]
            if not isinstance(raw_mc, dict):
                raise SuiteLoadError(
                    f"Task {i} 'methodology_commands' must be a mapping"
                )
            for methodology_name, cmd in raw_mc.items():
                if not isinstance(cmd, str):
                    raise SuiteLoadError(
                        f"Task {i}, methodology_commands['{methodology_name}'] must be a string"
                    )
                methodology_commands[methodology_name] = cmd

        tasks.append(
            TaskDefinition(
                id=task_raw["id"],
                description=task_raw["description"],
                spec=task_raw["spec"],
                validation_checks=checks,
                methodology_commands=methodology_commands,
            )
        )

    return SuiteDefinition(
        name=raw["name"],
        description=raw["description"],
        repo_url=raw["repo_url"],
        tasks=tasks,
    )


def validate_suite(suite: SuiteDefinition) -> list[str]:
    """Validate a loaded suite for semantic correctness.

    Returns a list of error messages. Empty list means valid.
    """
    errors: list[str] = []

    if not suite.name or not suite.name.strip():
        errors.append("Suite name must not be empty")

    if not suite.tasks:
        errors.append("Suite must contain at least one task")

    for task in suite.tasks:
        if not task.id or not task.id.strip():
            errors.append(f"Task has empty ID")
        if not task.spec or not task.spec.strip():
            errors.append(f"Task '{task.id}' has empty spec")
        for check in task.validation_checks:
            if not check.command or not check.command.strip():
                errors.append(
                    f"Task '{task.id}', check '{check.name}' has empty command"
                )

    return errors
