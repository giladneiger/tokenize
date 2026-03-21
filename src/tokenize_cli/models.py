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
    weight: float = 1.0


@dataclass
class TaskDefinition:
    """A single benchmark task within a suite.

    Attributes:
        methodology_commands: Mapping of methodology_name -> shell command template for
            invoking that methodology on this task. The placeholder '{spec}' in the
            command will be replaced with the shell-quoted task spec at execution time
            (via shlex.quote). Do NOT wrap {spec} in quotes in the template — quoting
            is automatic. If a methodology is not listed here, it cannot be
            auto-executed for this task (manual recording only).
    """

    id: str
    description: str
    spec: str
    validation_checks: list[ValidationCheck]
    methodology_commands: dict[str, str] = field(default_factory=dict)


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
    weight: float = 1.0


@dataclass
class JudgeScores:
    """Scores from an LLM judge evaluating code quality."""

    completeness: float
    correctness: float
    code_quality: float


@dataclass
class JudgeConfig:
    """Configuration for the LLM-as-judge step."""

    command_template: str
    timeout_seconds: int = 120


@dataclass
class RunRecord:
    """A single benchmark run: one methodology executing one task."""

    suite_name: str
    task_id: str
    methodology_name: str
    token_usage: TokenUsage
    lines_changed: int
    validation_results: list[ValidationResult]
    phases: dict[str, TokenUsage]
    run_id: Optional[str] = None
    timestamp: Optional[str] = None
    duration_seconds: Optional[float] = None
    judge_scores: Optional[JudgeScores] = None

    @property
    def completion_score(self) -> Optional[float]:
        """Weighted fraction of validation checks that passed, or None if not measurable.

        Returns None when no validation results exist (performance not measured)
        or when all weights are zero (no meaningful scoring possible),
        rather than 0.0 which would falsely indicate complete failure.

        Formula: sum(weight * passed) / sum(weight)
        """
        if not self.validation_results:
            return None
        total_weight = sum(v.weight for v in self.validation_results)
        if total_weight == 0:
            return None
        weighted_passed = sum(v.weight for v in self.validation_results if v.passed)
        return weighted_passed / total_weight
