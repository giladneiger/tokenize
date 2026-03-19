"""Benchmark runner — executes AI tools, validation checks, and assembles run records."""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from tokenize_cli.models import (
    RunRecord,
    TaskDefinition,
    TokenUsage,
    ValidationCheck,
    ValidationResult,
)


@dataclass
class ExecutionResult:
    """Result of executing an AI tool, including output and timing."""

    output: str
    duration_seconds: float


def execute_tool(
    task: TaskDefinition,
    tool_name: str,
    cwd: Path,
    timeout_seconds: int = 600,
) -> ExecutionResult:
    """Invoke an AI tool for a task and capture its full output and wall-clock time.

    The task's tool_commands dict must contain an entry for tool_name.
    The '{spec}' placeholder in the command is replaced with the shell-quoted
    task spec (via shlex.quote) to prevent shell injection.

    Args:
        task: The task definition containing the tool command template.
        tool_name: Which tool to invoke (key in task.tool_commands).
        cwd: Working directory for the tool invocation.
        timeout_seconds: Maximum time to wait for the tool to complete.

    Returns:
        ExecutionResult with combined stdout+stderr output and wall-clock duration.

    Raises:
        ValueError: If the task has no command for the given tool.
        TimeoutError: If the tool exceeds the timeout.
    """
    if tool_name not in task.tool_commands:
        raise ValueError(
            f"No tool command defined for '{tool_name}' in task '{task.id}'. "
            f"Available tools: {list(task.tool_commands.keys())}"
        )

    command_template = task.tool_commands[tool_name]
    # Shell-quote the spec to prevent injection from user-authored YAML
    command = command_template.replace("{spec}", shlex.quote(task.spec))

    start = time.monotonic()
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
        elapsed = time.monotonic() - start
        # Combine stdout and stderr — token usage info may appear in either
        return ExecutionResult(
            output=proc.stdout + "\n" + proc.stderr,
            duration_seconds=round(elapsed, 2),
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(
            f"Tool '{tool_name}' timed out after {timeout_seconds}s "
            f"on task '{task.id}'"
        ) from e


def run_validation_checks(
    checks: list[ValidationCheck],
    cwd: Optional[Path],
) -> list[ValidationResult]:
    """Execute validation checks as subprocesses and collect results.

    Args:
        checks: List of validation checks to run.
        cwd: Working directory for subprocess execution.

    Returns:
        List of ValidationResult, one per check.
    """
    results: list[ValidationResult] = []
    for check in checks:
        try:
            proc = subprocess.run(
                check.command,
                shell=True,
                cwd=str(cwd) if cwd else None,
                capture_output=True,
                text=True,
                timeout=check.timeout_seconds,
            )
            results.append(
                ValidationResult(
                    check_name=check.name,
                    passed=proc.returncode == 0,
                    exit_code=proc.returncode,
                    stdout=proc.stdout,
                    stderr=proc.stderr,
                )
            )
        except subprocess.TimeoutExpired:
            results.append(
                ValidationResult(
                    check_name=check.name,
                    passed=False,
                    exit_code=-1,
                    stdout="",
                    stderr=f"Timed out after {check.timeout_seconds}s",
                )
            )
    return results


def count_lines_changed(repo_path: Path, baseline_sha: str) -> int:
    """Count lines added + deleted since a baseline commit.

    Uses git diff --numstat to count changed lines.

    Args:
        repo_path: Path to the git repository.
        baseline_sha: The commit SHA to diff against.

    Returns:
        Total number of lines changed (added + deleted).
    """
    result = subprocess.run(
        ["git", "diff", "--numstat", baseline_sha, "HEAD"],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
    )
    total = 0
    for line in result.stdout.strip().split("\n"):
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) >= 2:
            added = int(parts[0]) if parts[0] != "-" else 0
            deleted = int(parts[1]) if parts[1] != "-" else 0
            total += added + deleted
    return total


def record_run(
    suite_name: str,
    task_id: str,
    tool_name: str,
    token_usage: TokenUsage,
    lines_changed: int,
    validation_results: list[ValidationResult],
    phases: dict[str, TokenUsage],
    duration_seconds: Optional[float] = None,
) -> RunRecord:
    """Assemble a RunRecord from execution data.

    Args:
        suite_name: Name of the benchmark suite.
        task_id: ID of the task within the suite.
        tool_name: Name of the AI tool used.
        token_usage: Total token usage for the run.
        lines_changed: Number of lines changed.
        validation_results: Results from validation checks.
        phases: Per-phase token usage breakdown.
        duration_seconds: Wall-clock time for tool execution, or None if not measured.

    Returns:
        A complete RunRecord.
    """
    return RunRecord(
        suite_name=suite_name,
        task_id=task_id,
        tool_name=tool_name,
        token_usage=token_usage,
        lines_changed=lines_changed,
        validation_results=validation_results,
        phases=phases,
        duration_seconds=duration_seconds,
    )
