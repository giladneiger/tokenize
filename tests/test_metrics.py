# tests/test_metrics.py
"""Tests for metrics computation engine.

These tests pin the metric formulas — any change must be intentional.
"""

import pytest
from tokenize_cli.metrics import (
    compute_tokens_per_loc,
    compute_efficiency_score,
    compute_fix_loop_overhead,
    compute_planning_to_execution_ratio,
    compute_cost,
    compute_scorecard,
    Scorecard,
)
from tokenize_cli.models import RunRecord, TokenUsage, ValidationResult, JudgeScores


def _make_record(**overrides) -> RunRecord:
    defaults = dict(
        suite_name="suite",
        task_id="task-1",
        methodology_name="claude-code",
        token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
        lines_changed=100,
        validation_results=[
            ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="", stderr=""),
        ],
        phases={
            "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
            "implementation": TokenUsage(input_tokens=50_000, output_tokens=30_000),
            "review": TokenUsage(input_tokens=20_000, output_tokens=10_000),
        },
    )
    defaults.update(overrides)
    return RunRecord(**defaults)


class TestTokensPerLOC:
    def test_basic(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=10_000, output_tokens=5_000),
            lines_changed=30,
        )
        assert compute_tokens_per_loc(record) == pytest.approx(500.0)

    def test_zero_loc_returns_infinity(self):
        record = _make_record(lines_changed=0)
        result = compute_tokens_per_loc(record)
        assert result == float("inf")


class TestEfficiencyScore:
    def test_perfect_completion(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0, stdout="", stderr=""),
                ValidationResult(check_name="b", passed=True, exit_code=0, stdout="", stderr=""),
            ],
        )
        # completion_score = 1.0, total_tokens = 150_000
        # efficiency = 1.0 / 150_000 * 1_000_000 = 6.667
        score = compute_efficiency_score(record)
        assert score == pytest.approx(1.0 / 150_000 * 1_000_000)

    def test_partial_completion(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0, stdout="", stderr=""),
                ValidationResult(check_name="b", passed=False, exit_code=1, stdout="", stderr=""),
            ],
        )
        # completion_score = 0.5
        score = compute_efficiency_score(record)
        assert score == pytest.approx(0.5 / 150_000 * 1_000_000)

    def test_zero_completion(self):
        record = _make_record(
            validation_results=[
                ValidationResult(check_name="a", passed=False, exit_code=1, stdout="", stderr=""),
            ],
        )
        score = compute_efficiency_score(record)
        assert score == 0.0

    def test_no_validation_checks_returns_none(self):
        record = _make_record(validation_results=[])
        score = compute_efficiency_score(record)
        assert score is None


class TestFixLoopOverhead:
    def test_with_review_phase(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
            phases={
                "planning": TokenUsage(input_tokens=20_000, output_tokens=10_000),
                "implementation": TokenUsage(input_tokens=50_000, output_tokens=25_000),
                "review": TokenUsage(input_tokens=30_000, output_tokens=15_000),
            },
        )
        # review tokens = 30_000 + 15_000 = 45_000
        # total tokens = 150_000
        # overhead = 45_000 / 150_000 = 0.3
        result = compute_fix_loop_overhead(record)
        assert result == pytest.approx(0.3)

    def test_no_review_phase(self):
        record = _make_record(
            phases={
                "planning": TokenUsage(input_tokens=20_000, output_tokens=10_000),
                "implementation": TokenUsage(input_tokens=50_000, output_tokens=25_000),
            },
        )
        result = compute_fix_loop_overhead(record)
        assert result == 0.0

    def test_no_phases(self):
        record = _make_record(phases={})
        result = compute_fix_loop_overhead(record)
        assert result is None


class TestPlanningToExecutionRatio:
    def test_basic(self):
        record = _make_record(
            phases={
                "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
                "implementation": TokenUsage(input_tokens=50_000, output_tokens=30_000),
            },
        )
        # planning = 40_000, implementation = 80_000
        # ratio = 40_000 / 80_000 = 0.5
        result = compute_planning_to_execution_ratio(record)
        assert result == pytest.approx(0.5)

    def test_no_implementation_phase(self):
        record = _make_record(
            phases={
                "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
            },
        )
        result = compute_planning_to_execution_ratio(record)
        assert result is None

    def test_no_planning_phase(self):
        record = _make_record(
            phases={
                "implementation": TokenUsage(input_tokens=50_000, output_tokens=30_000),
            },
        )
        result = compute_planning_to_execution_ratio(record)
        assert result == 0.0

    def test_no_phases(self):
        record = _make_record(phases={})
        result = compute_planning_to_execution_ratio(record)
        assert result is None


class TestComputeCost:
    def test_basic_pricing(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=1_000_000, output_tokens=500_000),
        )
        cost = compute_cost(record, input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == pytest.approx(10.5)

    def test_zero_tokens(self):
        record = _make_record(
            token_usage=TokenUsage(input_tokens=0, output_tokens=0),
        )
        cost = compute_cost(record, input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == 0.0


class TestScorecard:
    def test_compute_scorecard_single_run(self):
        record = _make_record()
        scorecard = compute_scorecard(
            [record],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert isinstance(scorecard, Scorecard)
        assert scorecard.total_runs == 1
        assert scorecard.avg_total_tokens == 150_000
        assert scorecard.avg_completion_score == 1.0
        assert scorecard.avg_tokens_per_loc == pytest.approx(1500.0)
        assert scorecard.avg_efficiency_score > 0
        assert scorecard.avg_cost == pytest.approx(
            100_000 * 3.0 / 1_000_000 + 50_000 * 15.0 / 1_000_000
        )

    def test_compute_scorecard_multiple_runs(self):
        r1 = _make_record(
            token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
            lines_changed=100,
        )
        r2 = _make_record(
            token_usage=TokenUsage(input_tokens=200_000, output_tokens=100_000),
            lines_changed=200,
        )
        scorecard = compute_scorecard(
            [r1, r2],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.total_runs == 2
        assert scorecard.avg_total_tokens == 225_000  # (150k + 300k) / 2

    def test_compute_scorecard_empty_runs(self):
        scorecard = compute_scorecard(
            [],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.total_runs == 0
        assert scorecard.avg_total_tokens == 0.0

    def test_scorecard_to_dict(self):
        record = _make_record()
        scorecard = compute_scorecard(
            [record],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        d = scorecard.to_dict()
        assert isinstance(d, dict)
        # All 15 expected keys (12 existing + 3 judge)
        expected_keys = {
            "total_runs", "avg_total_tokens", "avg_input_tokens",
            "avg_output_tokens", "avg_completion_score", "avg_tokens_per_loc",
            "avg_efficiency_score", "avg_cost", "avg_fix_loop_overhead",
            "avg_planning_to_execution_ratio", "full_pass_rate",
            "avg_duration_seconds",
            "avg_judge_completeness", "avg_judge_correctness", "avg_judge_code_quality",
        }
        assert set(d.keys()) == expected_keys

    def test_scorecard_with_duration(self):
        r1 = _make_record(duration_seconds=30.0)
        r2 = _make_record(duration_seconds=50.0)
        scorecard = compute_scorecard(
            [r1, r2],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.avg_duration_seconds == pytest.approx(40.0)

    def test_scorecard_no_duration(self):
        r1 = _make_record()  # duration_seconds defaults to None
        scorecard = compute_scorecard(
            [r1],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.avg_duration_seconds is None

    def test_scorecard_with_judge_scores(self):
        r1 = _make_record(judge_scores=JudgeScores(8.0, 9.0, 7.0))
        r2 = _make_record(judge_scores=JudgeScores(6.0, 7.0, 8.0))
        scorecard = compute_scorecard(
            [r1, r2],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.avg_judge_completeness == pytest.approx(7.0)
        assert scorecard.avg_judge_correctness == pytest.approx(8.0)
        assert scorecard.avg_judge_code_quality == pytest.approx(7.5)

    def test_scorecard_no_judge_scores(self):
        r1 = _make_record()  # no judge_scores
        scorecard = compute_scorecard(
            [r1],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        assert scorecard.avg_judge_completeness is None
        assert scorecard.avg_judge_correctness is None
        assert scorecard.avg_judge_code_quality is None

    def test_scorecard_mixed_judge_scores(self):
        """Some runs have judge scores, some don't."""
        r1 = _make_record(judge_scores=JudgeScores(8.0, 9.0, 7.0))
        r2 = _make_record()  # no judge_scores
        scorecard = compute_scorecard(
            [r1, r2],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        # Average only over runs that have scores
        assert scorecard.avg_judge_completeness == pytest.approx(8.0)
