"""Report generation — JSON and human-readable scorecards."""

from __future__ import annotations

import json
from typing import Optional

from rich.console import Console
from rich.table import Table

from tokenize_cli.metrics import Scorecard


def format_json_report(methodology_name: str, scorecard: Scorecard) -> str:
    """Format a scorecard as a JSON string.

    Args:
        methodology_name: The methodology this scorecard is for.
        scorecard: The computed scorecard.

    Returns:
        Pretty-printed JSON string.
    """
    return json.dumps(
        {"methodology_name": methodology_name, "scorecard": scorecard.to_dict()},
        indent=2,
    )


def format_table_report(methodology_name: str, scorecard: Scorecard) -> str:
    """Format a scorecard as a human-readable rich table string.

    Args:
        methodology_name: The methodology this scorecard is for.
        scorecard: The computed scorecard.

    Returns:
        String with formatted table output.
    """
    console = Console(record=True, width=80)
    table = Table(title=f"Scorecard: {methodology_name}", show_lines=True)
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Total Runs", str(scorecard.total_runs))
    table.add_row("Avg Total Tokens", f"{scorecard.avg_total_tokens:,.0f}")
    table.add_row("Avg Input Tokens", f"{scorecard.avg_input_tokens:,.0f}")
    table.add_row("Avg Output Tokens", f"{scorecard.avg_output_tokens:,.0f}")
    table.add_row(
        "Avg Completion Score",
        _fmt_optional_pct(scorecard.avg_completion_score),
    )
    table.add_row("Avg Tokens/LOC", f"{scorecard.avg_tokens_per_loc:,.1f}")
    table.add_row(
        "Avg Efficiency Score",
        f"{scorecard.avg_efficiency_score:.2f}" if scorecard.avg_efficiency_score is not None else "N/A",
    )
    table.add_row("Avg Cost", f"${scorecard.avg_cost:.2f}")
    table.add_row(
        "Fix-Loop Overhead",
        _fmt_optional_pct(scorecard.avg_fix_loop_overhead),
    )
    table.add_row(
        "Planning/Execution Ratio",
        _fmt_optional_pct(scorecard.avg_planning_to_execution_ratio),
    )
    table.add_row(
        "Full Pass Rate",
        _fmt_optional_pct(scorecard.full_pass_rate),
    )
    table.add_row(
        "Avg Duration",
        _fmt_optional_seconds(scorecard.avg_duration_seconds),
    )
    table.add_row(
        "Avg Judge: Completeness",
        _fmt_optional_score(scorecard.avg_judge_completeness),
    )
    table.add_row(
        "Avg Judge: Correctness",
        _fmt_optional_score(scorecard.avg_judge_correctness),
    )
    table.add_row(
        "Avg Judge: Code Quality",
        _fmt_optional_score(scorecard.avg_judge_code_quality),
    )

    console.print(table)
    return console.export_text()


def _fmt_optional_pct(value: Optional[float]) -> str:
    """Format an optional float as a percentage or N/A."""
    if value is None:
        return "N/A"
    return f"{value * 100:.1f}%"


def _fmt_optional_seconds(value: Optional[float]) -> str:
    """Format an optional duration in seconds or N/A."""
    if value is None:
        return "N/A"
    return f"{value:.1f}s"


def _fmt_optional_score(value: Optional[float]) -> str:
    """Format an optional score (0-10) or N/A."""
    if value is None:
        return "N/A"
    return f"{value:.1f}/10"


def format_comparison_report(
    scorecards: dict[str, Scorecard],
    output_format: str = "table",
) -> str:
    """Format a comparison of multiple methodologies' scorecards.

    Args:
        scorecards: Mapping of methodology_name -> Scorecard.
        output_format: Either "table" or "json".

    Returns:
        Formatted comparison string.

    Raises:
        ValueError: If no scorecards provided.
    """
    if not scorecards:
        raise ValueError("At least one scorecard is required for comparison")

    if output_format == "json":
        return json.dumps(
            {
                name: scorecard.to_dict()
                for name, scorecard in scorecards.items()
            },
            indent=2,
        )

    console = Console(record=True, width=120)
    table = Table(title="Methodology Comparison", show_lines=True)
    table.add_column("Metric", style="bold")
    for name in scorecards:
        table.add_column(name, justify="right")

    metrics = [
        ("Total Runs", lambda s: str(s.total_runs)),
        ("Avg Total Tokens", lambda s: f"{s.avg_total_tokens:,.0f}"),
        ("Avg Completion Score", lambda s: _fmt_optional_pct(s.avg_completion_score)),
        ("Avg Tokens/LOC", lambda s: f"{s.avg_tokens_per_loc:,.1f}"),
        ("Avg Efficiency Score", lambda s: f"{s.avg_efficiency_score:.2f}" if s.avg_efficiency_score is not None else "N/A"),
        ("Avg Cost", lambda s: f"${s.avg_cost:.2f}"),
        ("Fix-Loop Overhead", lambda s: _fmt_optional_pct(s.avg_fix_loop_overhead)),
        ("Planning/Exec Ratio", lambda s: _fmt_optional_pct(s.avg_planning_to_execution_ratio)),
        ("Full Pass Rate", lambda s: _fmt_optional_pct(s.full_pass_rate)),
        ("Avg Duration", lambda s: _fmt_optional_seconds(s.avg_duration_seconds)),
        ("Avg Judge: Completeness", lambda s: _fmt_optional_score(s.avg_judge_completeness)),
        ("Avg Judge: Correctness", lambda s: _fmt_optional_score(s.avg_judge_correctness)),
        ("Avg Judge: Code Quality", lambda s: _fmt_optional_score(s.avg_judge_code_quality)),
    ]

    for metric_name, formatter in metrics:
        row = [metric_name] + [formatter(sc) for sc in scorecards.values()]
        table.add_row(*row)

    console.print(table)
    return console.export_text()
