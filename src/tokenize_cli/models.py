"""Core data models for tokenize."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class TokenUsage:
    """Token usage for a single operation or aggregate."""

    input_tokens: int
    output_tokens: int

    @property
    def total_tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    def cost(self, input_price_per_mtok: float, output_price_per_mtok: float) -> float:
        """Calculate cost in dollars given per-million-token pricing."""
        return (
            self.input_tokens * input_price_per_mtok / 1_000_000
            + self.output_tokens * output_price_per_mtok / 1_000_000
        )


@dataclass
class ValidationCheck:
    """A single validation check within a benchmark task."""

    name: str
    command: str
    timeout_seconds: int = 300


@dataclass
class TaskDefinition:
    """A single benchmark task within a suite.

    Attributes:
        tool_commands: Mapping of tool_name -> shell command template for invoking
            that tool on this task. The placeholder '{spec}' in the command will be
            replaced with the shell-quoted task spec at execution time (via shlex.quote).
            Do NOT wrap {spec} in quotes in the template — quoting is automatic.
            If a tool is not listed here, it cannot be auto-executed for this task
            (manual recording only).
    """

    id: str
    description: str
    spec: str
    validation_checks: list[ValidationCheck]
    tool_commands: dict[str, str] = field(default_factory=dict)


@dataclass
class SuiteDefinition:
    """A complete benchmark suite — a collection of tasks."""

    name: str
    description: str
    repo_url: str
    tasks: list[TaskDefinition]

    def __post_init__(self) -> None:
        ids = [t.id for t in self.tasks]
        if len(ids) != len(set(ids)):
            dupes = [tid for tid in ids if ids.count(tid) > 1]
            raise ValueError(f"Duplicate task IDs: {set(dupes)}")


@dataclass
class ValidationResult:
    """Result of running a single validation check."""

    check_name: str
    passed: bool
    exit_code: int
    stdout: str
    stderr: str


@dataclass
class RunRecord:
    """A single benchmark run: one tool executing one task."""

    suite_name: str
    task_id: str
    tool_name: str
    token_usage: TokenUsage
    lines_changed: int
    validation_results: list[ValidationResult]
    phases: dict[str, TokenUsage]
    run_id: Optional[str] = None
    timestamp: Optional[str] = None
    duration_seconds: Optional[float] = None

    @property
    def completion_score(self) -> Optional[float]:
        """Fraction of validation checks that passed, or None if no checks.

        Returns None when no validation checks exist (performance not measured),
        rather than 0.0 which would falsely indicate complete failure.
        """
        if not self.validation_results:
            return None
        passed = sum(1 for v in self.validation_results if v.passed)
        return passed / len(self.validation_results)
