"""CLI entry point for tokenize."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Optional

import click

from tokenize_cli import __version__
from tokenize_cli.db import Database
from tokenize_cli.metrics import compute_scorecard
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult, JudgeScores, JudgeConfig
from tokenize_cli.parsers import ParserRegistry
from tokenize_cli.report import (
    format_json_report,
    format_table_report,
    format_comparison_report,
)
from tokenize_cli.runner import (
    execute_methodology,
    run_validation_checks,
    count_lines_changed,
    record_run,
    run_judge,
    get_git_diff,
)
from tokenize_cli.suite import load_suite, validate_suite, SuiteLoadError


DEFAULT_DB_PATH = Path.home() / ".tokenize" / "tokenize.db"


@click.group()
@click.version_option(version=__version__)
def main() -> None:
    """Tokenize — benchmark and compare token efficiency across AI coding methodologies."""
    pass


# ──────────────────────────────────────────────
#  Suite commands
# ──────────────────────────────────────────────


@main.group()
def suite() -> None:
    """Manage benchmark suites."""
    pass


@suite.command("validate")
@click.argument("path", type=click.Path(exists=False))
def suite_validate(path: str) -> None:
    """Validate a benchmark suite YAML file."""
    try:
        suite_def = load_suite(Path(path))
    except SuiteLoadError as e:
        raise click.ClickException(str(e))

    errors = validate_suite(suite_def)
    if errors:
        for err in errors:
            click.echo(f"  ERROR: {err}", err=True)
        raise click.ClickException(f"Suite has {len(errors)} validation error(s)")

    click.echo(
        f"OK — suite '{suite_def.name}' is valid "
        f"({len(suite_def.tasks)} task(s))"
    )


@suite.command("show")
@click.argument("path", type=click.Path(exists=False))
@click.option("--format", "fmt", type=click.Choice(["text", "json"]), default="text")
def suite_show(path: str, fmt: str) -> None:
    """Display suite details."""
    try:
        suite_def = load_suite(Path(path))
    except SuiteLoadError as e:
        raise click.ClickException(str(e))

    if fmt == "json":
        data = {
            "name": suite_def.name,
            "description": suite_def.description,
            "repo_url": suite_def.repo_url,
            "tasks": [
                {
                    "id": t.id,
                    "description": t.description,
                    "validation_checks": [
                        {"name": c.name, "command": c.command, "weight": c.weight}
                        for c in t.validation_checks
                    ],
                    "methodology_commands": t.methodology_commands,
                }
                for t in suite_def.tasks
            ],
        }
        click.echo(json.dumps(data, indent=2))
    else:
        click.echo(f"Suite: {suite_def.name}")
        click.echo(f"Description: {suite_def.description}")
        click.echo(f"Repo: {suite_def.repo_url}")
        click.echo(f"Tasks ({len(suite_def.tasks)}):")
        for task in suite_def.tasks:
            click.echo(f"  - {task.id}: {task.description}")
            for check in task.validation_checks:
                weight_str = f" (weight: {check.weight})" if check.weight != 1.0 else ""
                click.echo(f"    Check: {check.name} -> {check.command}{weight_str}")
            if task.methodology_commands:
                for methodology, cmd in task.methodology_commands.items():
                    click.echo(f"    Methodology [{methodology}]: {cmd}")


# ──────────────────────────────────────────────
#  Run commands
# ──────────────────────────────────────────────


@main.group()
def run() -> None:
    """Record and manage benchmark runs."""
    pass


@run.command("execute")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite-file", required=True, type=click.Path(exists=True),
              help="Path to the suite YAML file")
@click.option("--task", "task_id", required=True, help="Task ID to execute")
@click.option("--methodology", "methodology_name", required=True,
              help="Methodology name (must match a key in the task's methodology_commands)")
@click.option("--repo", "repo_path", required=True, type=click.Path(exists=True),
              help="Path to the target git repository")
@click.option("--parser", "parser_name", default=None,
              help="Parser to use for token extraction (defaults to methodology name)")
@click.option("--timeout", "timeout_seconds", type=int, default=600,
              help="Timeout for methodology execution in seconds")
@click.option("--phase", multiple=True,
              help="Phase token data: 'name:input:output' (repeatable)")
@click.option("--judge-command", default=None,
              help="Shell command template for LLM judge (use {prompt} placeholder). "
                   "If omitted, judge step is skipped.")
def run_execute(
    db_path: str,
    suite_file: str,
    task_id: str,
    methodology_name: str,
    repo_path: str,
    parser_name: Optional[str],
    timeout_seconds: int,
    phase: tuple[str, ...],
    judge_command: Optional[str],
) -> None:
    """Execute a benchmark task: invoke methodology, parse tokens, validate, record.

    This is the primary automated benchmarking path. It:
    1. Loads the suite and finds the specified task
    2. Records the git baseline (current HEAD)
    3. Invokes the AI methodology via the task's methodology_commands entry
    4. Parses token usage from the methodology's output
    5. Runs all validation checks defined in the task
    6. Counts lines changed since baseline
    7. Optionally runs LLM judge
    8. Records the complete run to the database
    """
    # Load suite and find task
    try:
        suite_def = load_suite(Path(suite_file))
    except SuiteLoadError as e:
        raise click.ClickException(str(e))

    task = None
    for t in suite_def.tasks:
        if t.id == task_id:
            task = t
            break
    if task is None:
        raise click.ClickException(
            f"Task '{task_id}' not found in suite '{suite_def.name}'. "
            f"Available: {[t.id for t in suite_def.tasks]}"
        )

    repo = Path(repo_path)

    # Record git baseline
    baseline_result = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo),
        capture_output=True,
        text=True,
    )
    if baseline_result.returncode != 0:
        raise click.ClickException(
            f"Failed to get git baseline in {repo}: {baseline_result.stderr}"
        )
    baseline_sha = baseline_result.stdout.strip()

    # Execute the methodology
    click.echo(f"Executing {methodology_name} on task '{task_id}'...")
    try:
        exec_result = execute_methodology(
            task=task,
            methodology_name=methodology_name,
            cwd=repo,
            timeout_seconds=timeout_seconds,
        )
    except ValueError as e:
        raise click.ClickException(str(e))
    except TimeoutError as e:
        raise click.ClickException(str(e))

    # Parse token usage
    effective_parser = parser_name or methodology_name
    try:
        parser = ParserRegistry.get(effective_parser)
    except KeyError as e:
        raise click.ClickException(str(e))
    try:
        token_usage = parser.parse(exec_result.output)
    except ValueError as e:
        raise click.ClickException(f"Failed to parse token usage: {e}")

    # Run validation checks
    click.echo(f"Running {len(task.validation_checks)} validation check(s)...")
    validation_results = run_validation_checks(task.validation_checks, cwd=repo)

    # Count lines changed
    lines_changed = count_lines_changed(repo, baseline_sha)

    # Parse manual phase overrides
    phases: dict[str, TokenUsage] = {}
    for phase_str in phase:
        parts = phase_str.split(":")
        if len(parts) != 3:
            raise click.ClickException(
                f"Invalid phase format '{phase_str}'. Expected 'name:input:output'"
            )
        name, inp, out = parts
        try:
            phases[name] = TokenUsage(input_tokens=int(inp), output_tokens=int(out))
        except ValueError:
            raise click.ClickException(
                f"Invalid phase token values in '{phase_str}'. "
                f"Input and output must be integers."
            )

    # Run judge (if configured)
    judge_scores = None
    if judge_command:
        judge_config = JudgeConfig(command_template=judge_command)
        diff = get_git_diff(repo, baseline_sha)
        judge_result = run_judge(judge_config, task.spec, diff)
        judge_scores = judge_result.scores
        for warning in judge_result.warnings:
            click.echo(f"  WARNING: {warning}", err=True)

    # Assemble and save
    record = record_run(
        suite_name=suite_def.name,
        task_id=task_id,
        methodology_name=methodology_name,
        token_usage=token_usage,
        lines_changed=lines_changed,
        validation_results=validation_results,
        phases=phases,
        duration_seconds=exec_result.duration_seconds,
        judge_scores=judge_scores,
    )

    _ensure_parent(Path(db_path))
    with Database(Path(db_path)) as db:
        run_id = db.save_run(record)

    # Report results
    passed = sum(1 for v in validation_results if v.passed)
    total_checks = len(validation_results)
    click.echo(
        f"Run recorded (ID: {run_id})\n"
        f"  Tokens: {token_usage.total_tokens:,} "
        f"(in: {token_usage.input_tokens:,}, out: {token_usage.output_tokens:,})\n"
        f"  Lines changed: {lines_changed}\n"
        f"  Duration: {exec_result.duration_seconds:.1f}s\n"
        f"  Validation: {passed}/{total_checks} checks passed"
    )


@run.command("execute-suite")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite-file", required=True, type=click.Path(exists=True),
              help="Path to the suite YAML file")
@click.option("--methodology", "methodology_name", required=True,
              help="Methodology name (must match a key in each task's methodology_commands)")
@click.option("--repo", "repo_path", required=True, type=click.Path(exists=True),
              help="Path to the target git repository")
@click.option("--parser", "parser_name", default=None,
              help="Parser to use for token extraction (defaults to methodology name)")
@click.option("--timeout", "timeout_seconds", type=int, default=600,
              help="Timeout for each methodology execution in seconds")
@click.option("--judge-command", default=None,
              help="Shell command template for LLM judge (use {prompt} placeholder). "
                   "If omitted, judge step is skipped.")
def run_execute_suite(
    db_path: str,
    suite_file: str,
    methodology_name: str,
    repo_path: str,
    parser_name: str | None,
    timeout_seconds: int,
    judge_command: Optional[str],
) -> None:
    """Execute all tasks in a suite for a given methodology.

    This is the primary automation entry point. It iterates every task in the
    suite, skips tasks that have no methodology_commands entry for the given
    methodology, and for each eligible task:
    1. Records the git baseline (current HEAD)
    2. Invokes the AI methodology
    3. Parses token usage from the methodology's output
    4. Runs validation checks
    5. Counts lines changed since baseline
    6. Optionally runs LLM judge
    7. Records the run to the database

    A summary is printed at the end with per-task results.
    """
    try:
        suite_def = load_suite(Path(suite_file))
    except SuiteLoadError as e:
        raise click.ClickException(str(e))

    repo = Path(repo_path)
    effective_parser = parser_name or methodology_name

    try:
        parser = ParserRegistry.get(effective_parser)
    except KeyError as e:
        raise click.ClickException(str(e))

    _ensure_parent(Path(db_path))
    results_summary: list[dict] = []

    with Database(Path(db_path)) as db:
        for task in suite_def.tasks:
            if methodology_name not in task.methodology_commands:
                click.echo(f"Skipping task '{task.id}' — no command for methodology '{methodology_name}'")
                continue

            click.echo(f"\n--- Executing task '{task.id}' with {methodology_name} ---")

            # Record git baseline
            baseline_result = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=str(repo),
                capture_output=True,
                text=True,
            )
            if baseline_result.returncode != 0:
                click.echo(f"  ERROR: Failed to get git baseline: {baseline_result.stderr}", err=True)
                continue
            baseline_sha = baseline_result.stdout.strip()

            # Execute the methodology
            try:
                exec_result = execute_methodology(
                    task=task,
                    methodology_name=methodology_name,
                    cwd=repo,
                    timeout_seconds=timeout_seconds,
                )
            except (ValueError, TimeoutError) as e:
                click.echo(f"  ERROR: {e}", err=True)
                continue

            # Parse token usage
            try:
                token_usage = parser.parse(exec_result.output)
            except ValueError as e:
                click.echo(f"  ERROR: Failed to parse tokens: {e}", err=True)
                continue

            # Run validation checks
            validation_results = run_validation_checks(task.validation_checks, cwd=repo)

            # Count lines changed
            lines_changed = count_lines_changed(repo, baseline_sha)

            # Run judge (if configured)
            judge_scores = None
            if judge_command:
                judge_config = JudgeConfig(command_template=judge_command)
                diff = get_git_diff(repo, baseline_sha)
                judge_result = run_judge(judge_config, task.spec, diff)
                judge_scores = judge_result.scores
                for warning in judge_result.warnings:
                    click.echo(f"  WARNING: {warning}", err=True)

            # Assemble and save
            record = record_run(
                suite_name=suite_def.name,
                task_id=task.id,
                methodology_name=methodology_name,
                token_usage=token_usage,
                lines_changed=lines_changed,
                validation_results=validation_results,
                phases={},
                duration_seconds=exec_result.duration_seconds,
                judge_scores=judge_scores,
            )
            run_id = db.save_run(record)

            passed = sum(1 for v in validation_results if v.passed)
            total_checks = len(validation_results)
            judge_str = ""
            if judge_scores:
                judge_str = (
                    f"  judge={judge_scores.completeness:.0f}/"
                    f"{judge_scores.correctness:.0f}/"
                    f"{judge_scores.code_quality:.0f}"
                )
            click.echo(
                f"  Recorded (ID: {run_id[:8]}): "
                f"tokens={token_usage.total_tokens:,}  "
                f"LOC={lines_changed}  "
                f"time={exec_result.duration_seconds:.1f}s  "
                f"checks={passed}/{total_checks}"
                + judge_str
            )
            results_summary.append({
                "task_id": task.id,
                "total_tokens": token_usage.total_tokens,
                "lines_changed": lines_changed,
                "duration": exec_result.duration_seconds,
                "checks_passed": passed,
                "checks_total": total_checks,
            })

    # Print summary
    click.echo(f"\n=== Suite '{suite_def.name}' complete ===")
    click.echo(f"Tasks executed: {len(results_summary)}/{len(suite_def.tasks)}")
    if results_summary:
        total_tokens = sum(r["total_tokens"] for r in results_summary)
        total_duration = sum(r["duration"] for r in results_summary)
        click.echo(f"Total tokens: {total_tokens:,}")
        click.echo(f"Total duration: {total_duration:.1f}s")


@run.command("record")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite", "suite_name", required=True, help="Suite name")
@click.option("--task", "task_id", required=True, help="Task ID")
@click.option("--methodology", "methodology_name", required=True, help="Methodology name (e.g. claude-code)")
@click.option("--log-file", type=click.Path(exists=True), default=None,
              help="Path to methodology output log (parsed for token usage)")
@click.option("--input-tokens", type=int, default=None, help="Manual input token count")
@click.option("--output-tokens", type=int, default=None, help="Manual output token count")
@click.option("--lines-changed", type=int, required=True, help="Lines changed")
@click.option("--duration-seconds", type=float, default=None,
              help="Wall-clock execution time in seconds")
@click.option("--phase", multiple=True,
              help="Phase token data: 'name:input:output' (repeatable)")
@click.option("--validation-result", "validation_results_raw", multiple=True,
              help="Validation result: 'check_name:pass' or 'check_name:fail' (repeatable)")
@click.option("--judge-completeness", type=float, default=None,
              help="Manual judge completeness score (0-10)")
@click.option("--judge-correctness", type=float, default=None,
              help="Manual judge correctness score (0-10)")
@click.option("--judge-code-quality", type=float, default=None,
              help="Manual judge code quality score (0-10)")
def run_record(
    db_path: str,
    suite_name: str,
    task_id: str,
    methodology_name: str,
    log_file: Optional[str],
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    lines_changed: int,
    duration_seconds: Optional[float],
    phase: tuple[str, ...],
    validation_results_raw: tuple[str, ...],
    judge_completeness: Optional[float],
    judge_correctness: Optional[float],
    judge_code_quality: Optional[float],
) -> None:
    """Record a benchmark run manually with token usage data.

    Token usage can be provided either via a --log-file (parsed by the
    methodology-specific parser) or via --input-tokens and --output-tokens directly.

    Validation results can be supplied via --validation-result flags to
    populate the completion score (otherwise it defaults to None).
    """
    # Resolve token usage
    if log_file:
        try:
            parser = ParserRegistry.get(methodology_name)
        except KeyError:
            raise click.ClickException(
                f"No parser registered for methodology '{methodology_name}'. "
                f"Use --input-tokens/--output-tokens instead, or register a parser."
            )
        log_text = Path(log_file).read_text()
        token_usage = parser.parse(log_text)
    elif input_tokens is not None and output_tokens is not None:
        token_usage = TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
    else:
        raise click.ClickException(
            "Provide either --log-file or both --input-tokens and --output-tokens"
        )

    # Parse manual phase overrides
    phases: dict[str, TokenUsage] = {}
    for phase_str in phase:
        parts = phase_str.split(":")
        if len(parts) != 3:
            raise click.ClickException(
                f"Invalid phase format '{phase_str}'. Expected 'name:input:output'"
            )
        name, inp, out = parts
        try:
            phases[name] = TokenUsage(input_tokens=int(inp), output_tokens=int(out))
        except ValueError:
            raise click.ClickException(
                f"Invalid phase token values in '{phase_str}'. "
                f"Input and output must be integers."
            )

    # Parse validation results
    validation_results: list[ValidationResult] = []
    for vr_str in validation_results_raw:
        parts = vr_str.split(":")
        if len(parts) != 2 or parts[1] not in ("pass", "fail"):
            raise click.ClickException(
                f"Invalid validation-result format '{vr_str}'. "
                f"Expected 'check_name:pass' or 'check_name:fail'"
            )
        check_name, outcome = parts
        validation_results.append(
            ValidationResult(
                check_name=check_name,
                passed=(outcome == "pass"),
                exit_code=0 if outcome == "pass" else 1,
                stdout="",
                stderr="",
            )
        )

    # Parse judge scores
    judge_scores = None
    if any(s is not None for s in [judge_completeness, judge_correctness, judge_code_quality]):
        if not all(s is not None for s in [judge_completeness, judge_correctness, judge_code_quality]):
            raise click.ClickException(
                "All three judge scores must be provided together: "
                "--judge-completeness, --judge-correctness, --judge-code-quality"
            )
        for name, value in [
            ("--judge-completeness", judge_completeness),
            ("--judge-correctness", judge_correctness),
            ("--judge-code-quality", judge_code_quality),
        ]:
            if not (0 <= value <= 10):
                raise click.ClickException(
                    f"{name} must be between 0 and 10 (got {value})"
                )
        judge_scores = JudgeScores(
            completeness=judge_completeness,
            correctness=judge_correctness,
            code_quality=judge_code_quality,
        )

    record = RunRecord(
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

    _ensure_parent(Path(db_path))
    with Database(Path(db_path)) as db:
        run_id = db.save_run(record)
    click.echo(f"Run recorded (ID: {run_id})")


@run.command("list")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite", "suite_name", default=None)
@click.option("--methodology", "methodology_name", default=None)
@click.option("--format", "fmt", type=click.Choice(["text", "json"]), default="text")
def run_list(db_path: str, suite_name: Optional[str], methodology_name: Optional[str], fmt: str) -> None:
    """List recorded benchmark runs."""
    if not Path(db_path).exists():
        click.echo("No runs recorded yet.")
        return
    with Database(Path(db_path)) as db:
        runs = db.list_runs(suite_name=suite_name, methodology_name=methodology_name)

    if fmt == "json":
        data = [
            {
                "run_id": r.run_id,
                "suite_name": r.suite_name,
                "task_id": r.task_id,
                "methodology_name": r.methodology_name,
                "total_tokens": r.token_usage.total_tokens,
                "lines_changed": r.lines_changed,
                "completion_score": r.completion_score,
                "duration_seconds": r.duration_seconds,
                "timestamp": r.timestamp,
            }
            for r in runs
        ]
        click.echo(json.dumps(data, indent=2))
    else:
        if not runs:
            click.echo("No runs found.")
            return
        for r in runs:
            score_str = f"{r.completion_score:.0%}" if r.completion_score is not None else "N/A"
            duration_str = f"{r.duration_seconds:.1f}s" if r.duration_seconds is not None else ""
            click.echo(
                f"  {r.run_id[:8]}  {r.suite_name}/{r.task_id}  "
                f"methodology={r.methodology_name}  tokens={r.token_usage.total_tokens:,}  "
                f"LOC={r.lines_changed}  score={score_str}"
                + (f"  time={duration_str}" if duration_str else "")
            )


# ──────────────────────────────────────────────
#  Report commands
# ──────────────────────────────────────────────


@main.group()
def report() -> None:
    """Generate benchmark reports and scorecards."""
    pass


@report.command("scorecard")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--methodology", "methodology_name", required=True)
@click.option("--suite", "suite_name", default=None)
@click.option("--input-price", type=float, required=True,
              help="Input token price per million tokens (USD)")
@click.option("--output-price", type=float, required=True,
              help="Output token price per million tokens (USD)")
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
def report_scorecard(
    db_path: str,
    methodology_name: str,
    suite_name: Optional[str],
    input_price: float,
    output_price: float,
    fmt: str,
) -> None:
    """Generate a scorecard for a specific methodology."""
    if not Path(db_path).exists():
        click.echo("No runs recorded yet.")
        return
    with Database(Path(db_path)) as db:
        runs = db.list_runs(suite_name=suite_name, methodology_name=methodology_name)

    if not runs:
        raise click.ClickException(f"No runs found for methodology '{methodology_name}'")

    scorecard = compute_scorecard(runs, input_price, output_price)

    if fmt == "json":
        click.echo(format_json_report(methodology_name, scorecard))
    else:
        click.echo(format_table_report(methodology_name, scorecard))


@report.command("compare")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--methodologies", required=True,
              help="Comma-separated list of methodology names to compare")
@click.option("--suite", "suite_name", default=None)
@click.option("--input-price", type=float, required=True)
@click.option("--output-price", type=float, required=True)
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
def report_compare(
    db_path: str,
    methodologies: str,
    suite_name: Optional[str],
    input_price: float,
    output_price: float,
    fmt: str,
) -> None:
    """Compare scorecards across multiple methodologies."""
    if not Path(db_path).exists():
        click.echo("No runs recorded yet.")
        return
    methodology_names = [m.strip() for m in methodologies.split(",")]

    scorecards = {}
    with Database(Path(db_path)) as db:
        for methodology_name in methodology_names:
            runs = db.list_runs(suite_name=suite_name, methodology_name=methodology_name)
            if runs:
                scorecards[methodology_name] = compute_scorecard(runs, input_price, output_price)

    if not scorecards:
        raise click.ClickException("No runs found for any of the specified methodologies")

    if fmt == "json":
        click.echo(format_comparison_report(scorecards, output_format="json"))
    else:
        click.echo(format_comparison_report(scorecards, output_format="table"))


# ──────────────────────────────────────────────
#  Parsers commands
# ──────────────────────────────────────────────


@main.group()
def parsers() -> None:
    """Manage token parsers."""
    pass


@parsers.command("list")
def parsers_list() -> None:
    """List available token parsers."""
    available = ParserRegistry.list_available()
    click.echo("Available parsers:")
    for name in available:
        click.echo(f"  - {name}")


# ──────────────────────────────────────────────
#  Helpers
# ──────────────────────────────────────────────


def _ensure_parent(path: Path) -> None:
    """Ensure parent directory exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
