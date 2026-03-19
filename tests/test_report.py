# tests/test_report.py
"""Tests for report generation."""

import json
import pytest
from tokenize_cli.report import format_json_report, format_table_report, format_comparison_report
from tokenize_cli.metrics import Scorecard


def _make_scorecard(**overrides) -> Scorecard:
    defaults = dict(
        total_runs=5,
        avg_total_tokens=150_000.0,
        avg_input_tokens=100_000.0,
        avg_output_tokens=50_000.0,
        avg_completion_score=0.85,
        avg_tokens_per_loc=1500.0,
        avg_efficiency_score=5.67,
        avg_cost=1.05,
        avg_fix_loop_overhead=0.25,
        avg_planning_to_execution_ratio=0.4,
        full_pass_rate=0.6,
        avg_duration_seconds=45.0,
    )
    defaults.update(overrides)
    return Scorecard(**defaults)


class TestJsonReport:
    def test_valid_json(self):
        scorecard = _make_scorecard()
        output = format_json_report("claude-code", scorecard)
        parsed = json.loads(output)
        assert parsed["tool_name"] == "claude-code"
        assert parsed["scorecard"]["total_runs"] == 5
        assert parsed["scorecard"]["avg_total_tokens"] == 150_000.0

    def test_all_fields_present(self):
        scorecard = _make_scorecard()
        output = format_json_report("claude-code", scorecard)
        parsed = json.loads(output)
        sc = parsed["scorecard"]
        expected_keys = {
            "total_runs", "avg_total_tokens", "avg_input_tokens",
            "avg_output_tokens", "avg_completion_score", "avg_tokens_per_loc",
            "avg_efficiency_score", "avg_cost", "avg_fix_loop_overhead",
            "avg_planning_to_execution_ratio", "full_pass_rate",
            "avg_duration_seconds",
        }
        assert set(sc.keys()) == expected_keys

    def test_none_values_serialized_as_null(self):
        scorecard = _make_scorecard(
            avg_fix_loop_overhead=None,
            avg_planning_to_execution_ratio=None,
        )
        output = format_json_report("tool", scorecard)
        parsed = json.loads(output)
        assert parsed["scorecard"]["avg_fix_loop_overhead"] is None


class TestTableReport:
    def test_contains_tool_name(self):
        scorecard = _make_scorecard()
        output = format_table_report("claude-code", scorecard)
        assert "claude-code" in output

    def test_contains_key_metrics(self):
        scorecard = _make_scorecard()
        output = format_table_report("claude-code", scorecard)
        assert "150,000" in output or "150000" in output
        assert "85" in output  # completion score 0.85 displayed as 85%
        assert "$1.05" in output or "1.05" in output

    def test_handles_none_overhead(self):
        scorecard = _make_scorecard(avg_fix_loop_overhead=None)
        output = format_table_report("tool", scorecard)
        assert "N/A" in output or "n/a" in output or "-" in output


class TestComparisonReport:
    def test_compare_two_tools(self):
        sc_a = _make_scorecard(avg_total_tokens=100_000.0, avg_cost=0.80)
        sc_b = _make_scorecard(avg_total_tokens=200_000.0, avg_cost=1.60)
        output = format_comparison_report(
            {"claude-code": sc_a, "aider": sc_b}
        )
        assert "claude-code" in output
        assert "aider" in output

    def test_compare_empty_raises(self):
        with pytest.raises(ValueError, match="[Aa]t least"):
            format_comparison_report({})

    def test_comparison_json_format(self):
        sc_a = _make_scorecard()
        sc_b = _make_scorecard()
        output = format_comparison_report(
            {"tool-a": sc_a, "tool-b": sc_b},
            output_format="json",
        )
        parsed = json.loads(output)
        assert "tool-a" in parsed
        assert "tool-b" in parsed
