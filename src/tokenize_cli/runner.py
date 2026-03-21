"""Benchmark runner — executes AI methodologies, validation checks, and assembles run records."""

from __future__ import annotations

import json
import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from tokenize_cli.models import (
    JudgeConfig,
    JudgeScores,
    RunRecord,
    TaskDefinition,
    TokenUsage,
    ValidationCheck,
    ValidationResult,
)


@dataclass
class ExecutionResult:
    """Result of executing an AI methodology, including output and timing."""

    output: str
    stderr: str
    duration_seconds: float


@dataclass
class JudgeResult:
    """Result of running the LLM judge."""

    scores: Optional[JudgeScores]
    warnings: list[str]


def execute_methodology(
    task: TaskDefinition,
    methodology_name: str,
    cwd: Path,
    timeout_seconds: int = 600,
) -> ExecutionResult:
    """Invoke an AI methodology for a task and capture its full output and wall-clock time.

    The task's methodology_commands dict must contain an entry for methodology_name.
    The '{spec}' placeholder in the command is replaced with the shell-quoted
    task spec (via shlex.quote) to prevent shell injection.

    Args:
        task: The task definition containing the methodology command template.
        methodology_name: Which methodology to invoke (key in task.methodology_commands).
        cwd: Working directory for the methodology invocation.
        timeout_seconds: Maximum time to wait for the methodology to complete.

    Returns:
        ExecutionResult with combined stdout+stderr output and wall-clock duration.

    Raises:
        ValueError: If the task has no command for the given methodology.
        TimeoutError: If the methodology exceeds the timeout.
    """
    if methodology_name not in task.methodology_commands:
        raise ValueError(
            f"No methodology command defined for '{methodology_name}' in task '{task.id}'. "
            f"Available methodologies: {list(task.methodology_commands.keys())}"
        )

    command_template = task.methodology_commands[methodology_name]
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
        # Try stdout first (for JSON output), fall back to combined
        # This prevents stderr from corrupting JSON output
        return ExecutionResult(
            output=proc.stdout,
            stderr=proc.stderr,
            duration_seconds=round(elapsed, 2),
        )
    except subprocess.TimeoutExpired as e:
        raise TimeoutError(
            f"Methodology '{methodology_name}' timed out after {timeout_seconds}s "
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
                    weight=check.weight,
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
                    weight=check.weight,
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


def get_git_diff(repo_path: Path, baseline_sha: str) -> str:
    """Get the git diff between baseline and HEAD.

    Args:
        repo_path: Path to the git repository.
        baseline_sha: The commit SHA to diff against.

    Returns:
        The diff text, or empty string on failure.
    """
    result = subprocess.run(
        ["git", "diff", baseline_sha, "HEAD"],
        cwd=str(repo_path),
        capture_output=True,
        text=True,
    )
    return result.stdout


def build_judge_prompt(spec: str, diff: str) -> str:
    """Build the prompt for the LLM judge.

    Args:
        spec: The task specification.
        diff: The git diff of changes made.

    Returns:
        The assembled prompt string.
    """
    return (
        "You are evaluating code changes made by an AI coding assistant "
        "against a task specification.\n\n"
        "## Task Specification\n"
        f"{spec}\n\n"
        "## Code Changes (git diff)\n"
        f"{diff}\n\n"
        "Score the changes on three dimensions, each from 0 to 10:\n"
        "- completeness: How fully does the implementation address the spec?\n"
        "- correctness: Is the implementation correct and free of bugs?\n"
        "- code_quality: Is the code clean, idiomatic, and well-structured?\n\n"
        "Return ONLY a JSON object with these three keys and numeric values. "
        "No other text."
    )


def run_judge(
    judge_config: JudgeConfig,
    spec: str,
    diff: str,
) -> JudgeResult:
    """Execute the LLM judge and parse its scores.

    Args:
        judge_config: Configuration for the judge command.
        spec: The task specification.
        diff: The git diff of changes.

    Returns:
        JudgeResult with scores (or None on failure) and any warning messages.
        This function never raises — all errors are captured as warnings.
    """
    prompt = build_judge_prompt(spec, diff)
    command = judge_config.command_template.replace("{prompt}", shlex.quote(prompt))

    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=judge_config.timeout_seconds,
        )
    except subprocess.TimeoutExpired:
        return JudgeResult(
            scores=None,
            warnings=[f"Judge timed out after {judge_config.timeout_seconds}s, skipping judge scores"],
        )

    if proc.returncode != 0:
        return JudgeResult(
            scores=None,
            warnings=[f"Judge command exited with code {proc.returncode}, skipping judge scores"],
        )

    try:
        data = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return JudgeResult(scores=None, warnings=["Judge returned invalid JSON, skipping judge scores"])

    try:
        completeness = float(data["completeness"])
        correctness = float(data["correctness"])
        code_quality = float(data["code_quality"])
    except (KeyError, TypeError, ValueError):
        return JudgeResult(
            scores=None,
            warnings=["Judge JSON missing required fields or invalid values, skipping judge scores"],
        )

    # Validate scores are in the expected 0-10 range
    for name, value in [("completeness", completeness), ("correctness", correctness), ("code_quality", code_quality)]:
        if not (0 <= value <= 10):
            return JudgeResult(
                scores=None,
                warnings=[f"Judge score '{name}' = {value} is outside 0-10 range, skipping judge scores"],
            )

    return JudgeResult(
        scores=JudgeScores(completeness=completeness, correctness=correctness, code_quality=code_quality),
        warnings=[],
    )


def record_run(
    suite_name: str,
    task_id: str,
    methodology_name: str,
    token_usage: TokenUsage,
    lines_changed: int,
    validation_results: list[ValidationResult],
    phases: dict[str, TokenUsage],
    duration_seconds: Optional[float] = None,
    judge_scores: Optional[JudgeScores] = None,
) -> RunRecord:
    """Assemble a RunRecord from execution data.

    Args:
        suite_name: Name of the benchmark suite.
        task_id: ID of the task within the suite.
        methodology_name: Name of the AI methodology used.
        token_usage: Total token usage for the run.
        lines_changed: Number of lines changed.
        validation_results: Results from validation checks.
        phases: Per-phase token usage breakdown.
        duration_seconds: Wall-clock time for methodology execution, or None if not measured.
        judge_scores: Optional judge scores for the run.

    Returns:
        A complete RunRecord.
    """
    return RunRecord(
        suite_name=suite_name,
        task_id=task_id,
        methodology_name=methodology_name,
        token_usage=token_usage,
        lines_changed=lines_changed,
        validation_results=validation_results,
        phases=phases,
        duration_seconds=duration_seconds,
        judge_scores=judge_scores,
    )
