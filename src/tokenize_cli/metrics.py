"""Pure-function metrics computation engine.

All metric formulas are in this module. Each function takes a RunRecord
(or list thereof) and returns a computed value. No I/O, no side effects.

Formula definitions:
    - tokens_per_loc: total_tokens / lines_changed
    - efficiency_score: (completion_score / total_tokens) * 1_000_000
    - fix_loop_overhead: review_phase_tokens / total_tokens
    - planning_to_execution_ratio: planning_phase_tokens / implementation_phase_tokens
    - cost: input_tokens * input_price/M + output_tokens * output_price/M
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from tokenize_cli.models import RunRecord


def compute_tokens_per_loc(record: RunRecord) -> float:
    """Total tokens divided by lines changed.

    Returns float('inf') if lines_changed is 0.
    """
    if record.lines_changed == 0:
        return float("inf")
    return record.token_usage.total_tokens / record.lines_changed


def compute_efficiency_score(record: RunRecord) -> Optional[float]:
    """Completion score per million tokens.

    Formula: (completion_score / total_tokens) * 1_000_000
    Returns None if completion_score is None (no checks defined).
    Returns 0.0 if completion_score is 0.0.
    """
    if record.completion_score is None:
        return None
    if record.completion_score == 0.0:
        return 0.0
    total = record.token_usage.total_tokens
    if total == 0:
        return 0.0
    return (record.completion_score / total) * 1_000_000


def compute_fix_loop_overhead(record: RunRecord) -> Optional[float]:
    """Fraction of total tokens spent in review/fix phases.

    Returns None if no phase data is available.
    Returns 0.0 if phases exist but no review phase.
    """
    if not record.phases:
        return None

    review_tokens = 0
    for phase_name, usage in record.phases.items():
        if "review" in phase_name.lower() or "fix" in phase_name.lower():
            review_tokens += usage.total_tokens

    total = record.token_usage.total_tokens
    if total == 0:
        return 0.0
    return review_tokens / total


def compute_planning_to_execution_ratio(record: RunRecord) -> Optional[float]:
    """Ratio of planning tokens to implementation tokens.

    Returns None if no phase data or no implementation phase.
    Returns 0.0 if phases exist with implementation but no planning.
    """
    if not record.phases:
        return None

    planning_tokens = 0
    impl_tokens = 0

    for phase_name, usage in record.phases.items():
        if "planning" in phase_name.lower() or "plan" in phase_name.lower():
            planning_tokens += usage.total_tokens
        if "implementation" in phase_name.lower() or "execution" in phase_name.lower():
            impl_tokens += usage.total_tokens

    if impl_tokens == 0:
        return None

    return planning_tokens / impl_tokens


def compute_cost(
    record: RunRecord,
    input_price_per_mtok: float,
    output_price_per_mtok: float,
) -> float:
    """Compute dollar cost for a run."""
    return record.token_usage.cost(input_price_per_mtok, output_price_per_mtok)


@dataclass
class Scorecard:
    """Aggregated metrics across multiple runs."""

    total_runs: int
    avg_total_tokens: float
    avg_input_tokens: float
    avg_output_tokens: float
    avg_completion_score: Optional[float]
    avg_tokens_per_loc: float
    avg_efficiency_score: Optional[float]
    avg_cost: float
    avg_fix_loop_overhead: Optional[float]
    avg_planning_to_execution_ratio: Optional[float]
    full_pass_rate: Optional[float]
    avg_duration_seconds: Optional[float]
    avg_judge_completeness: Optional[float] = None
    avg_judge_correctness: Optional[float] = None
    avg_judge_code_quality: Optional[float] = None

    def to_dict(self) -> dict:
        """Convert to a plain dict for JSON serialization."""
        return {
            "total_runs": self.total_runs,
            "avg_total_tokens": self.avg_total_tokens,
            "avg_input_tokens": self.avg_input_tokens,
            "avg_output_tokens": self.avg_output_tokens,
            "avg_completion_score": self.avg_completion_score,
            "avg_tokens_per_loc": self.avg_tokens_per_loc,
            "avg_efficiency_score": self.avg_efficiency_score,
            "avg_cost": self.avg_cost,
            "avg_fix_loop_overhead": self.avg_fix_loop_overhead,
            "avg_planning_to_execution_ratio": self.avg_planning_to_execution_ratio,
            "full_pass_rate": self.full_pass_rate,
            "avg_duration_seconds": self.avg_duration_seconds,
            "avg_judge_completeness": self.avg_judge_completeness,
            "avg_judge_correctness": self.avg_judge_correctness,
            "avg_judge_code_quality": self.avg_judge_code_quality,
        }


def _safe_avg(values: list[float]) -> float:
    """Average of a list, returning 0.0 for empty lists."""
    if not values:
        return 0.0
    return sum(values) / len(values)


def _safe_avg_optional(values: list[Optional[float]]) -> Optional[float]:
    """Average of optional values, skipping None. Returns None if all None."""
    valid = [v for v in values if v is not None]
    if not valid:
        return None
    return sum(valid) / len(valid)


def compute_scorecard(
    records: list[RunRecord],
    input_price_per_mtok: float,
    output_price_per_mtok: float,
) -> Scorecard:
    """Compute an aggregate scorecard across multiple runs.

    Args:
        records: List of RunRecords to aggregate.
        input_price_per_mtok: Input token price per million tokens.
        output_price_per_mtok: Output token price per million tokens.

    Returns:
        Scorecard with averaged metrics.
    """
    if not records:
        return Scorecard(
            total_runs=0,
            avg_total_tokens=0.0,
            avg_input_tokens=0.0,
            avg_output_tokens=0.0,
            avg_completion_score=None,
            avg_tokens_per_loc=0.0,
            avg_efficiency_score=None,
            avg_cost=0.0,
            avg_fix_loop_overhead=None,
            avg_planning_to_execution_ratio=None,
            full_pass_rate=None,
            avg_duration_seconds=None,
            avg_judge_completeness=None,
            avg_judge_correctness=None,
            avg_judge_code_quality=None,
        )

    total_tokens = [r.token_usage.total_tokens for r in records]
    input_tokens = [r.token_usage.input_tokens for r in records]
    output_tokens = [r.token_usage.output_tokens for r in records]
    completion_scores = [r.completion_score for r in records]
    tokens_per_loc = [compute_tokens_per_loc(r) for r in records]
    efficiency_scores = [compute_efficiency_score(r) for r in records]
    costs = [
        compute_cost(r, input_price_per_mtok, output_price_per_mtok)
        for r in records
    ]
    fix_overheads = [compute_fix_loop_overhead(r) for r in records]
    planning_ratios = [compute_planning_to_execution_ratio(r) for r in records]
    durations = [r.duration_seconds for r in records]

    # Full pass rate: fraction of runs where completion_score == 1.0
    # (i.e. all validation checks passed). Only considers runs that have
    # validation checks (completion_score is not None). Returns None if
    # no runs have validation checks.
    scored_runs = [r for r in records if r.completion_score is not None]
    if scored_runs:
        full_pass_count = sum(1 for r in scored_runs if r.completion_score == 1.0)
        full_pass_rate: Optional[float] = full_pass_count / len(scored_runs)
    else:
        full_pass_rate = None

    # For tokens_per_loc, filter out inf values for averaging
    finite_tpl = [t for t in tokens_per_loc if t != float("inf")]

    # Judge score averages
    judge_completeness_vals = [
        r.judge_scores.completeness for r in records if r.judge_scores is not None
    ]
    judge_correctness_vals = [
        r.judge_scores.correctness for r in records if r.judge_scores is not None
    ]
    judge_quality_vals = [
        r.judge_scores.code_quality for r in records if r.judge_scores is not None
    ]

    return Scorecard(
        total_runs=len(records),
        avg_total_tokens=_safe_avg(total_tokens),
        avg_input_tokens=_safe_avg(input_tokens),
        avg_output_tokens=_safe_avg(output_tokens),
        avg_completion_score=_safe_avg_optional(completion_scores),
        avg_tokens_per_loc=_safe_avg(finite_tpl),
        avg_efficiency_score=_safe_avg_optional(efficiency_scores),
        avg_cost=_safe_avg(costs),
        avg_fix_loop_overhead=_safe_avg_optional(fix_overheads),
        avg_planning_to_execution_ratio=_safe_avg_optional(planning_ratios),
        full_pass_rate=full_pass_rate,
        avg_duration_seconds=_safe_avg_optional(durations),
        avg_judge_completeness=_safe_avg(judge_completeness_vals) if judge_completeness_vals else None,
        avg_judge_correctness=_safe_avg(judge_correctness_vals) if judge_correctness_vals else None,
        avg_judge_code_quality=_safe_avg(judge_quality_vals) if judge_quality_vals else None,
    )
