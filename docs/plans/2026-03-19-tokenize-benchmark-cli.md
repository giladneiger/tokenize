# Tokenize — AI Coding Tool Benchmarking CLI Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use trycycle-executing to implement this plan task-by-task.

**Goal:** Build a CLI tool that defines benchmark suites of coding tasks, automatically captures token usage when running them through different AI coding methodologies, and produces scorecards comparing efficiency and performance across tools.

**Architecture:** A Python CLI application using Click, with SQLite for run data storage. Benchmark suites are YAML-defined collections of tasks, each with a spec and validation script. Token usage is captured by parsing tool-specific output via a pluggable parser system. A metrics engine computes all derived metrics from raw run data, and a report generator produces both JSON and human-readable scorecards.

**Tech Stack:** Python 3.11+, Click (CLI), SQLite (storage via Python stdlib sqlite3), PyYAML (suite definitions), rich (terminal output formatting), pytest (testing)

---

## Architectural Decisions

### Decision 1: SQLite for storage (not flat JSON/YAML files)

**Why:** Run data is inherently relational — runs belong to suites, have associated metrics, reference tools. SQLite gives us queryable aggregation (AVG, SUM, GROUP BY for scorecards), ACID guarantees, concurrent-read support, and zero external dependencies (Python stdlib). Flat files would require hand-rolling queries and risk corruption on concurrent writes.

**Trade-off:** Slightly more upfront schema work vs. massive simplification of reporting queries.

### Decision 2: YAML for benchmark suite definitions (not TOML, not code)

**Why:** Suites are user-authored declarative configuration. YAML handles nested structures (task specs, validation commands) more naturally than TOML. It's the dominant format for similar tools (Docker Compose, GitHub Actions, k8s). We avoid Python-as-config because suites must be shareable, versionable, and tool-agnostic.

### Decision 3: Pluggable token parser system via a simple registry

**Why:** Each AI tool (Claude Code, Aider, Codex CLI, etc.) reports token usage differently. Rather than if/else chains, we use a parser registry where each parser is a small class that knows how to extract token counts from a specific tool's output. New tools are added by writing one class and registering it. This is the key extensibility point.

**Implementation:** A base `TokenParser` ABC with `parse(log_text) -> TokenUsage` method. A `ParserRegistry` that maps tool names to parser classes. Claude Code parser ships as the first implementation.

### Decision 4: Validation via subprocess execution of user-defined commands

**Why:** Each benchmark task defines its own validation commands (e.g., `pytest tests/`, `npm test`, `cargo build`). The tool executes these as subprocesses, captures exit codes and output, and computes a completion score. This is maximally flexible — any language, any test framework.

### Decision 5: Click with CliRunner for testing (not argparse)

**Why:** Click provides a `CliRunner` that executes CLI commands in-process without spawning subprocesses, making integration tests fast and deterministic. Click also handles help text, argument validation, and subcommands idiomatically.

### Decision 6: src layout with pyproject.toml

**Why:** Modern Python standard. Prevents accidental imports of the source tree during testing. `pyproject.toml` is the PEP 621 standard for project metadata.

### Decision 7: Separation of metric formulas into a pure-function metrics module

**Why:** The metric definitions (tokens per LOC, efficiency score, etc.) are the core intellectual property of this tool. They must be independently testable with known inputs/outputs, and their formulas must be pinned in tests so changes are intentional. A pure-function module with no I/O dependencies enables this.

---

## Project Structure

```
tokenize/
├── pyproject.toml
├── src/
│   └── tokenize_cli/
│       ├── __init__.py
│       ├── cli.py                    # Click CLI entry point
│       ├── models.py                 # Data models (dataclasses)
│       ├── db.py                     # SQLite schema + CRUD operations
│       ├── suite.py                  # Suite loading/validation from YAML
│       ├── runner.py                 # Benchmark task execution orchestrator
│       ├── parsers/
│       │   ├── __init__.py           # Parser registry
│       │   ├── base.py              # TokenParser ABC + TokenUsage model
│       │   └── claude_code.py       # Claude Code output parser
│       ├── metrics.py               # Pure-function metric computations
│       └── report.py                # Scorecard generation (JSON + table)
├── tests/
│   ├── conftest.py                  # Shared fixtures (tmp_path, db, etc.)
│   ├── fixtures/
│   │   ├── sample_suite.yaml        # Valid sample suite for testing
│   │   ├── claude_code_output.txt   # Realistic Claude Code token output
│   │   └── invalid_suite.yaml       # Malformed suite for error testing
│   ├── test_models.py
│   ├── test_db.py
│   ├── test_suite.py
│   ├── test_runner.py
│   ├── test_parsers.py
│   ├── test_metrics.py
│   ├── test_report.py
│   └── test_cli.py
├── docs/
│   └── plans/
│       └── 2026-03-19-tokenize-benchmark-cli.md
└── .gitignore
```

---

## Task 1: Project Skeleton and Configuration

**Files:**
- Create: `pyproject.toml`
- Create: `src/tokenize_cli/__init__.py`
- Modify: `.gitignore`

**Step 1: Create pyproject.toml**

```toml
[build-system]
requires = ["setuptools>=68.0", "setuptools-scm"]
build-backend = "setuptools.backends._legacy:_Backend"

[project]
name = "tokenize-cli"
version = "0.1.0"
description = "Benchmark and compare token efficiency across AI coding tools and methodologies"
requires-python = ">=3.11"
dependencies = [
    "click>=8.1",
    "pyyaml>=6.0",
    "rich>=13.0",
]

[project.optional-dependencies]
dev = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
]

[project.scripts]
tokenize = "tokenize_cli.cli:main"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
```

**Step 2: Create src/tokenize_cli/__init__.py**

```python
"""Tokenize — benchmark and compare token efficiency across AI coding tools."""

__version__ = "0.1.0"
```

**Step 3: Update .gitignore**

Append to existing `.gitignore`:

```
.worktrees
__pycache__/
*.pyc
*.egg-info/
dist/
build/
.venv/
*.db
.pytest_cache/
```

**Step 4: Install project in editable mode and verify**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pip install -e ".[dev]"`
Expected: Successful installation

**Step 5: Commit**

```bash
git add pyproject.toml src/tokenize_cli/__init__.py .gitignore
git commit -m "feat: initialize project skeleton with pyproject.toml and src layout"
```

---

## Task 2: Data Models

**Files:**
- Create: `src/tokenize_cli/models.py`
- Create: `tests/test_models.py`

**Step 1: Write failing tests for data models**

```python
# tests/test_models.py
"""Tests for core data models."""

import pytest
from dataclasses import FrozenInstanceError
from tokenize_cli.models import (
    TokenUsage,
    TaskDefinition,
    ValidationCheck,
    SuiteDefinition,
    RunRecord,
    ValidationResult,
)


class TestTokenUsage:
    def test_total_tokens(self):
        usage = TokenUsage(input_tokens=1000, output_tokens=500)
        assert usage.total_tokens == 1500

    def test_zero_tokens(self):
        usage = TokenUsage(input_tokens=0, output_tokens=0)
        assert usage.total_tokens == 0

    def test_cost_calculation_with_pricing(self):
        usage = TokenUsage(input_tokens=1_000_000, output_tokens=500_000)
        # $3/MTok input, $15/MTok output for Claude Sonnet
        cost = usage.cost(input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == pytest.approx(10.5)  # 3.0 + 7.5

    def test_cost_zero_tokens(self):
        usage = TokenUsage(input_tokens=0, output_tokens=0)
        cost = usage.cost(input_price_per_mtok=3.0, output_price_per_mtok=15.0)
        assert cost == 0.0


class TestValidationCheck:
    def test_creation(self):
        check = ValidationCheck(
            name="unit-tests",
            command="pytest tests/ -v",
            timeout_seconds=60,
        )
        assert check.name == "unit-tests"
        assert check.command == "pytest tests/ -v"
        assert check.timeout_seconds == 60

    def test_default_timeout(self):
        check = ValidationCheck(name="build", command="make build")
        assert check.timeout_seconds == 300


class TestTaskDefinition:
    def test_creation(self):
        task = TaskDefinition(
            id="add-login-endpoint",
            description="Add a /login POST endpoint with JWT auth",
            spec="Implement a login endpoint that accepts username/password and returns a JWT.",
            validation_checks=[
                ValidationCheck(name="tests", command="pytest tests/test_login.py"),
            ],
        )
        assert task.id == "add-login-endpoint"
        assert len(task.validation_checks) == 1

    def test_empty_validation_checks(self):
        task = TaskDefinition(
            id="simple-task",
            description="A task with no checks",
            spec="Do something",
            validation_checks=[],
        )
        assert task.validation_checks == []


class TestSuiteDefinition:
    def test_creation(self):
        suite = SuiteDefinition(
            name="python-backend-suite",
            description="Backend coding tasks for Python APIs",
            repo_url="https://github.com/example/repo",
            tasks=[
                TaskDefinition(
                    id="task-1",
                    description="Task 1",
                    spec="Do thing 1",
                    validation_checks=[],
                ),
            ],
        )
        assert suite.name == "python-backend-suite"
        assert len(suite.tasks) == 1

    def test_task_ids_must_be_unique(self):
        with pytest.raises(ValueError, match="Duplicate task IDs"):
            SuiteDefinition(
                name="bad-suite",
                description="Has duplicates",
                repo_url="https://github.com/example/repo",
                tasks=[
                    TaskDefinition(id="dup", description="A", spec="A", validation_checks=[]),
                    TaskDefinition(id="dup", description="B", spec="B", validation_checks=[]),
                ],
            )


class TestValidationResult:
    def test_passed(self):
        result = ValidationResult(
            check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""
        )
        assert result.passed is True

    def test_failed(self):
        result = ValidationResult(
            check_name="tests", passed=False, exit_code=1, stdout="", stderr="FAIL"
        )
        assert result.passed is False


class TestRunRecord:
    def test_creation(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=TokenUsage(input_tokens=5000, output_tokens=3000),
            lines_changed=42,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
            ],
            phases={"planning": TokenUsage(input_tokens=2000, output_tokens=1000),
                     "implementation": TokenUsage(input_tokens=3000, output_tokens=2000)},
        )
        assert record.suite_name == "my-suite"
        assert record.token_usage.total_tokens == 8000
        assert record.lines_changed == 42
        assert record.completion_score == 1.0

    def test_completion_score_partial(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0, stdout="", stderr=""),
                ValidationResult(check_name="b", passed=False, exit_code=1, stdout="", stderr=""),
                ValidationResult(check_name="c", passed=True, exit_code=0, stdout="", stderr=""),
            ],
            phases={},
        )
        assert record.completion_score == pytest.approx(2 / 3)

    def test_completion_score_no_checks(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
        )
        assert record.completion_score == 0.0
```

**Step 2: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_models.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'tokenize_cli.models'`

**Step 3: Implement the models**

```python
# src/tokenize_cli/models.py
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
    """A single benchmark task within a suite."""

    id: str
    description: str
    spec: str
    validation_checks: list[ValidationCheck]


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

    @property
    def completion_score(self) -> float:
        """Fraction of validation checks that passed (0.0 if no checks)."""
        if not self.validation_results:
            return 0.0
        passed = sum(1 for v in self.validation_results if v.passed)
        return passed / len(self.validation_results)
```

**Step 4: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_models.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/tokenize_cli/models.py tests/test_models.py
git commit -m "feat: add core data models with TokenUsage, TaskDefinition, SuiteDefinition, RunRecord"
```

---

## Task 3: Token Parser System

**Files:**
- Create: `src/tokenize_cli/parsers/__init__.py`
- Create: `src/tokenize_cli/parsers/base.py`
- Create: `src/tokenize_cli/parsers/claude_code.py`
- Create: `tests/test_parsers.py`
- Create: `tests/fixtures/claude_code_output.txt`

**Step 1: Create the Claude Code output fixture**

Create `tests/fixtures/claude_code_output.txt` with a realistic Claude Code session output. Claude Code prints a usage summary at the end of a session that looks like:

```
 ╭──────────────────────────────────────────────╮
 │ ✻ Welcome to Claude Code!                    │
 ╰──────────────────────────────────────────────╯

[... session output ...]

> /cost

Total cost: $1.23
Total input tokens: 150,000
Total output tokens: 45,000
```

Additionally, Claude Code JSONL logs (found in `~/.claude/projects/*/`) contain structured entries. We'll support both the terminal summary and a simpler approach parsing the final cost/token summary lines.

The fixture should contain:

```text
Some task output here...
Working on the implementation...

Total cost:            $1.23
Total input tokens:    150,000
Total output tokens:   45,000
```

**Step 2: Write failing tests for the parser system**

```python
# tests/test_parsers.py
"""Tests for token parser system."""

import pytest
from pathlib import Path
from tokenize_cli.parsers.base import TokenParser, TokenUsage
from tokenize_cli.parsers.claude_code import ClaudeCodeParser
from tokenize_cli.parsers import ParserRegistry


FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestTokenParserABC:
    def test_cannot_instantiate_base(self):
        with pytest.raises(TypeError):
            TokenParser()  # type: ignore[abstract]


class TestClaudeCodeParser:
    def test_parse_standard_output(self):
        log_text = (FIXTURES_DIR / "claude_code_output.txt").read_text()
        parser = ClaudeCodeParser()
        usage = parser.parse(log_text)
        assert usage.input_tokens == 150_000
        assert usage.output_tokens == 45_000

    def test_parse_no_commas(self):
        log_text = "Total input tokens: 5000\nTotal output tokens: 2000\n"
        parser = ClaudeCodeParser()
        usage = parser.parse(log_text)
        assert usage.input_tokens == 5000
        assert usage.output_tokens == 2000

    def test_parse_with_whitespace_variations(self):
        log_text = (
            "Total input tokens:  1,200,000\n"
            "Total output tokens:  300,000\n"
        )
        parser = ClaudeCodeParser()
        usage = parser.parse(log_text)
        assert usage.input_tokens == 1_200_000
        assert usage.output_tokens == 300_000

    def test_parse_missing_input_tokens(self):
        log_text = "Total output tokens: 5000\n"
        parser = ClaudeCodeParser()
        with pytest.raises(ValueError, match="[Ii]nput tokens"):
            parser.parse(log_text)

    def test_parse_missing_output_tokens(self):
        log_text = "Total input tokens: 5000\n"
        parser = ClaudeCodeParser()
        with pytest.raises(ValueError, match="[Oo]utput tokens"):
            parser.parse(log_text)

    def test_parse_empty_input(self):
        parser = ClaudeCodeParser()
        with pytest.raises(ValueError):
            parser.parse("")

    def test_tool_name(self):
        assert ClaudeCodeParser.tool_name == "claude-code"

    def test_parse_with_phase_markers(self):
        """Test parsing output that includes phase information."""
        log_text = (
            "[phase:planning]\n"
            "Planning the implementation...\n"
            "Phase input tokens: 50,000\n"
            "Phase output tokens: 20,000\n"
            "[phase:implementation]\n"
            "Implementing the feature...\n"
            "Phase input tokens: 100,000\n"
            "Phase output tokens: 25,000\n"
            "Total input tokens: 150,000\n"
            "Total output tokens: 45,000\n"
        )
        parser = ClaudeCodeParser()
        usage = parser.parse(log_text)
        assert usage.input_tokens == 150_000
        assert usage.output_tokens == 45_000

    def test_parse_phases(self):
        """Test phase-level token extraction."""
        log_text = (
            "[phase:planning]\n"
            "Planning the implementation...\n"
            "Phase input tokens: 50,000\n"
            "Phase output tokens: 20,000\n"
            "[phase:implementation]\n"
            "Implementing the feature...\n"
            "Phase input tokens: 100,000\n"
            "Phase output tokens: 25,000\n"
            "Total input tokens: 150,000\n"
            "Total output tokens: 45,000\n"
        )
        parser = ClaudeCodeParser()
        phases = parser.parse_phases(log_text)
        assert "planning" in phases
        assert phases["planning"].input_tokens == 50_000
        assert phases["planning"].output_tokens == 20_000
        assert "implementation" in phases
        assert phases["implementation"].input_tokens == 100_000
        assert phases["implementation"].output_tokens == 25_000

    def test_parse_phases_no_phases_returns_empty(self):
        log_text = "Total input tokens: 5000\nTotal output tokens: 2000\n"
        parser = ClaudeCodeParser()
        phases = parser.parse_phases(log_text)
        assert phases == {}


class TestParserRegistry:
    def test_get_parser_by_name(self):
        parser = ParserRegistry.get("claude-code")
        assert isinstance(parser, ClaudeCodeParser)

    def test_get_unknown_parser_raises(self):
        with pytest.raises(KeyError, match="no-such-tool"):
            ParserRegistry.get("no-such-tool")

    def test_list_available(self):
        available = ParserRegistry.list_available()
        assert "claude-code" in available

    def test_register_custom_parser(self):
        class MyParser(TokenParser):
            tool_name = "my-custom-tool"

            def parse(self, log_text: str) -> TokenUsage:
                return TokenUsage(input_tokens=0, output_tokens=0)

            def parse_phases(self, log_text: str) -> dict[str, TokenUsage]:
                return {}

        ParserRegistry.register(MyParser)
        parser = ParserRegistry.get("my-custom-tool")
        assert isinstance(parser, MyParser)

        # Clean up to avoid polluting other tests
        ParserRegistry._registry.pop("my-custom-tool", None)
```

**Step 3: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_parsers.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 4: Create the fixture file**

```text
Some task output here...
Working on the implementation...

Total cost:            $1.23
Total input tokens:    150,000
Total output tokens:   45,000
```

Save as `tests/fixtures/claude_code_output.txt`.

**Step 5: Implement the parser base class**

```python
# src/tokenize_cli/parsers/base.py
"""Base class for token parsers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from tokenize_cli.models import TokenUsage


class TokenParser(ABC):
    """Abstract base class for tool-specific token parsers.

    Each parser knows how to extract token usage from a specific
    AI coding tool's output.
    """

    tool_name: str  # Must be set by subclasses

    @abstractmethod
    def parse(self, log_text: str) -> TokenUsage:
        """Parse total token usage from tool output.

        Args:
            log_text: The raw text output from the tool's session.

        Returns:
            TokenUsage with input and output token counts.

        Raises:
            ValueError: If token information cannot be extracted.
        """
        ...

    @abstractmethod
    def parse_phases(self, log_text: str) -> dict[str, TokenUsage]:
        """Parse per-phase token usage from tool output.

        Args:
            log_text: The raw text output from the tool's session.

        Returns:
            Dict mapping phase names to their TokenUsage.
            Empty dict if no phase information is available.
        """
        ...
```

**Step 6: Implement the Claude Code parser**

```python
# src/tokenize_cli/parsers/claude_code.py
"""Token parser for Claude Code CLI output."""

from __future__ import annotations

import re

from tokenize_cli.models import TokenUsage
from tokenize_cli.parsers.base import TokenParser


class ClaudeCodeParser(TokenParser):
    """Parses token usage from Claude Code CLI output.

    Expects lines like:
        Total input tokens:    150,000
        Total output tokens:   45,000

    Optionally parses phase markers:
        [phase:planning]
        Phase input tokens: 50,000
        Phase output tokens: 20,000
    """

    tool_name = "claude-code"

    _TOTAL_INPUT_RE = re.compile(r"Total input tokens:\s+([\d,]+)")
    _TOTAL_OUTPUT_RE = re.compile(r"Total output tokens:\s+([\d,]+)")
    _PHASE_HEADER_RE = re.compile(r"\[phase:(\w+)\]")
    _PHASE_INPUT_RE = re.compile(r"Phase input tokens:\s+([\d,]+)")
    _PHASE_OUTPUT_RE = re.compile(r"Phase output tokens:\s+([\d,]+)")

    @staticmethod
    def _parse_int(s: str) -> int:
        """Parse an integer from a string, stripping commas."""
        return int(s.replace(",", ""))

    def parse(self, log_text: str) -> TokenUsage:
        input_match = self._TOTAL_INPUT_RE.search(log_text)
        if not input_match:
            raise ValueError(
                "Could not find input tokens in output. "
                "Expected a line matching: Total input tokens: <number>"
            )

        output_match = self._TOTAL_OUTPUT_RE.search(log_text)
        if not output_match:
            raise ValueError(
                "Could not find output tokens in output. "
                "Expected a line matching: Total output tokens: <number>"
            )

        return TokenUsage(
            input_tokens=self._parse_int(input_match.group(1)),
            output_tokens=self._parse_int(output_match.group(1)),
        )

    def parse_phases(self, log_text: str) -> dict[str, TokenUsage]:
        phases: dict[str, TokenUsage] = {}
        lines = log_text.split("\n")
        current_phase: str | None = None

        for line in lines:
            header_match = self._PHASE_HEADER_RE.search(line)
            if header_match:
                current_phase = header_match.group(1)
                continue

            if current_phase is not None:
                input_match = self._PHASE_INPUT_RE.search(line)
                if input_match:
                    input_tokens = self._parse_int(input_match.group(1))
                    # Initialize or update
                    if current_phase not in phases:
                        phases[current_phase] = TokenUsage(
                            input_tokens=input_tokens, output_tokens=0
                        )
                    else:
                        phases[current_phase] = TokenUsage(
                            input_tokens=input_tokens,
                            output_tokens=phases[current_phase].output_tokens,
                        )

                output_match = self._PHASE_OUTPUT_RE.search(line)
                if output_match:
                    output_tokens = self._parse_int(output_match.group(1))
                    if current_phase not in phases:
                        phases[current_phase] = TokenUsage(
                            input_tokens=0, output_tokens=output_tokens
                        )
                    else:
                        phases[current_phase] = TokenUsage(
                            input_tokens=phases[current_phase].input_tokens,
                            output_tokens=output_tokens,
                        )

        return phases
```

**Step 7: Implement the parser registry**

```python
# src/tokenize_cli/parsers/__init__.py
"""Token parser registry."""

from __future__ import annotations

from typing import Type

from tokenize_cli.parsers.base import TokenParser, TokenUsage
from tokenize_cli.parsers.claude_code import ClaudeCodeParser


class ParserRegistry:
    """Registry of available token parsers, keyed by tool name."""

    _registry: dict[str, Type[TokenParser]] = {}

    @classmethod
    def register(cls, parser_class: Type[TokenParser]) -> None:
        """Register a parser class by its tool_name."""
        cls._registry[parser_class.tool_name] = parser_class

    @classmethod
    def get(cls, tool_name: str) -> TokenParser:
        """Get an instantiated parser for the given tool.

        Raises:
            KeyError: If no parser is registered for the tool name.
        """
        if tool_name not in cls._registry:
            raise KeyError(
                f"No parser registered for tool '{tool_name}'. "
                f"Available: {list(cls._registry.keys())}"
            )
        return cls._registry[tool_name]()

    @classmethod
    def list_available(cls) -> list[str]:
        """List all registered tool names."""
        return sorted(cls._registry.keys())


# Auto-register built-in parsers
ParserRegistry.register(ClaudeCodeParser)

__all__ = ["ParserRegistry", "TokenParser", "TokenUsage", "ClaudeCodeParser"]
```

**Step 8: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_parsers.py -v`
Expected: All tests PASS

**Step 9: Commit**

```bash
git add src/tokenize_cli/parsers/ tests/test_parsers.py tests/fixtures/claude_code_output.txt
git commit -m "feat: add pluggable token parser system with Claude Code parser"
```

---

## Task 4: SQLite Database Layer

**Files:**
- Create: `src/tokenize_cli/db.py`
- Create: `tests/test_db.py`

**Step 1: Write failing tests**

```python
# tests/test_db.py
"""Tests for SQLite database layer."""

import json
import pytest
from pathlib import Path
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult


@pytest.fixture
def db(tmp_path: Path) -> Database:
    """Create a fresh database in a temp directory."""
    return Database(tmp_path / "test.db")


class TestDatabaseInit:
    def test_creates_db_file(self, tmp_path: Path):
        db_path = tmp_path / "test.db"
        assert not db_path.exists()
        Database(db_path)
        assert db_path.exists()

    def test_creates_tables(self, db: Database):
        tables = db.list_tables()
        assert "runs" in tables

    def test_idempotent_init(self, tmp_path: Path):
        db_path = tmp_path / "test.db"
        Database(db_path)
        Database(db_path)  # Should not raise


class TestSaveAndLoadRun:
    def _make_record(self, **overrides) -> RunRecord:
        defaults = dict(
            suite_name="test-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=TokenUsage(input_tokens=10000, output_tokens=5000),
            lines_changed=50,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
                ValidationResult(check_name="lint", passed=False, exit_code=1, stdout="", stderr="error"),
            ],
            phases={"planning": TokenUsage(input_tokens=4000, output_tokens=2000),
                     "implementation": TokenUsage(input_tokens=6000, output_tokens=3000)},
        )
        defaults.update(overrides)
        return RunRecord(**defaults)

    def test_save_and_load_roundtrip(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        assert run_id is not None

        loaded = db.get_run(run_id)
        assert loaded is not None
        assert loaded.suite_name == "test-suite"
        assert loaded.task_id == "task-1"
        assert loaded.tool_name == "claude-code"
        assert loaded.token_usage.input_tokens == 10000
        assert loaded.token_usage.output_tokens == 5000
        assert loaded.lines_changed == 50
        assert len(loaded.validation_results) == 2
        assert loaded.validation_results[0].passed is True
        assert loaded.validation_results[1].passed is False
        assert loaded.phases["planning"].input_tokens == 4000

    def test_save_assigns_run_id(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        assert run_id is not None
        assert len(run_id) > 0

    def test_save_assigns_timestamp(self, db: Database):
        record = self._make_record()
        run_id = db.save_run(record)
        loaded = db.get_run(run_id)
        assert loaded.timestamp is not None

    def test_get_nonexistent_run(self, db: Database):
        loaded = db.get_run("nonexistent-id")
        assert loaded is None


class TestQueryRuns:
    def _make_record(self, **overrides) -> RunRecord:
        defaults = dict(
            suite_name="test-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=TokenUsage(input_tokens=10000, output_tokens=5000),
            lines_changed=50,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="OK", stderr=""),
            ],
            phases={},
        )
        defaults.update(overrides)
        return RunRecord(**defaults)

    def test_list_runs_by_suite(self, db: Database):
        db.save_run(self._make_record(suite_name="suite-a", task_id="t1"))
        db.save_run(self._make_record(suite_name="suite-a", task_id="t2"))
        db.save_run(self._make_record(suite_name="suite-b", task_id="t1"))

        runs_a = db.list_runs(suite_name="suite-a")
        assert len(runs_a) == 2

        runs_b = db.list_runs(suite_name="suite-b")
        assert len(runs_b) == 1

    def test_list_runs_by_tool(self, db: Database):
        db.save_run(self._make_record(tool_name="claude-code"))
        db.save_run(self._make_record(tool_name="aider"))
        db.save_run(self._make_record(tool_name="claude-code"))

        runs = db.list_runs(tool_name="claude-code")
        assert len(runs) == 2

    def test_list_runs_by_suite_and_tool(self, db: Database):
        db.save_run(self._make_record(suite_name="s1", tool_name="claude-code"))
        db.save_run(self._make_record(suite_name="s1", tool_name="aider"))
        db.save_run(self._make_record(suite_name="s2", tool_name="claude-code"))

        runs = db.list_runs(suite_name="s1", tool_name="claude-code")
        assert len(runs) == 1

    def test_list_all_runs(self, db: Database):
        db.save_run(self._make_record(task_id="t1"))
        db.save_run(self._make_record(task_id="t2"))
        db.save_run(self._make_record(task_id="t3"))

        runs = db.list_runs()
        assert len(runs) == 3

    def test_delete_run(self, db: Database):
        run_id = db.save_run(self._make_record())
        assert db.get_run(run_id) is not None
        db.delete_run(run_id)
        assert db.get_run(run_id) is None
```

**Step 2: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_db.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement the database layer**

```python
# src/tokenize_cli/db.py
"""SQLite database layer for benchmark run storage."""

from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from tokenize_cli.models import RunRecord, TokenUsage, ValidationResult


class Database:
    """SQLite-backed storage for benchmark runs."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._conn = sqlite3.connect(str(db_path))
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS runs (
                run_id TEXT PRIMARY KEY,
                suite_name TEXT NOT NULL,
                task_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                input_tokens INTEGER NOT NULL,
                output_tokens INTEGER NOT NULL,
                lines_changed INTEGER NOT NULL,
                validation_results_json TEXT NOT NULL,
                phases_json TEXT NOT NULL,
                timestamp TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_runs_suite ON runs(suite_name);
            CREATE INDEX IF NOT EXISTS idx_runs_tool ON runs(tool_name);
            CREATE INDEX IF NOT EXISTS idx_runs_suite_tool ON runs(suite_name, tool_name);
            """
        )
        self._conn.commit()

    def list_tables(self) -> list[str]:
        """List all tables in the database."""
        cursor = self._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        )
        return [row["name"] for row in cursor.fetchall()]

    def save_run(self, record: RunRecord) -> str:
        """Save a run record and return its assigned run_id."""
        run_id = record.run_id or str(uuid.uuid4())
        timestamp = record.timestamp or datetime.now(timezone.utc).isoformat()

        validation_json = json.dumps(
            [
                {
                    "check_name": v.check_name,
                    "passed": v.passed,
                    "exit_code": v.exit_code,
                    "stdout": v.stdout,
                    "stderr": v.stderr,
                }
                for v in record.validation_results
            ]
        )

        phases_json = json.dumps(
            {
                name: {
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                }
                for name, usage in record.phases.items()
            }
        )

        self._conn.execute(
            """
            INSERT INTO runs (run_id, suite_name, task_id, tool_name,
                              input_tokens, output_tokens, lines_changed,
                              validation_results_json, phases_json, timestamp)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                run_id,
                record.suite_name,
                record.task_id,
                record.tool_name,
                record.token_usage.input_tokens,
                record.token_usage.output_tokens,
                record.lines_changed,
                validation_json,
                phases_json,
                timestamp,
            ),
        )
        self._conn.commit()
        return run_id

    def get_run(self, run_id: str) -> Optional[RunRecord]:
        """Retrieve a single run by ID, or None if not found."""
        cursor = self._conn.execute(
            "SELECT * FROM runs WHERE run_id = ?", (run_id,)
        )
        row = cursor.fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_runs(
        self,
        suite_name: Optional[str] = None,
        tool_name: Optional[str] = None,
    ) -> list[RunRecord]:
        """List runs, optionally filtered by suite and/or tool."""
        conditions: list[str] = []
        params: list[str] = []

        if suite_name is not None:
            conditions.append("suite_name = ?")
            params.append(suite_name)
        if tool_name is not None:
            conditions.append("tool_name = ?")
            params.append(tool_name)

        query = "SELECT * FROM runs"
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " ORDER BY timestamp DESC"

        cursor = self._conn.execute(query, params)
        return [self._row_to_record(row) for row in cursor.fetchall()]

    def delete_run(self, run_id: str) -> None:
        """Delete a run by ID."""
        self._conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
        self._conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> RunRecord:
        """Convert a database row to a RunRecord."""
        validation_data = json.loads(row["validation_results_json"])
        validation_results = [
            ValidationResult(
                check_name=v["check_name"],
                passed=v["passed"],
                exit_code=v["exit_code"],
                stdout=v["stdout"],
                stderr=v["stderr"],
            )
            for v in validation_data
        ]

        phases_data = json.loads(row["phases_json"])
        phases = {
            name: TokenUsage(
                input_tokens=data["input_tokens"],
                output_tokens=data["output_tokens"],
            )
            for name, data in phases_data.items()
        }

        return RunRecord(
            run_id=row["run_id"],
            suite_name=row["suite_name"],
            task_id=row["task_id"],
            tool_name=row["tool_name"],
            token_usage=TokenUsage(
                input_tokens=row["input_tokens"],
                output_tokens=row["output_tokens"],
            ),
            lines_changed=row["lines_changed"],
            validation_results=validation_results,
            phases=phases,
            timestamp=row["timestamp"],
        )

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()
```

**Step 4: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_db.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/tokenize_cli/db.py tests/test_db.py
git commit -m "feat: add SQLite database layer for benchmark run storage"
```

---

## Task 5: Suite Loading and Validation

**Files:**
- Create: `src/tokenize_cli/suite.py`
- Create: `tests/test_suite.py`
- Create: `tests/fixtures/sample_suite.yaml`
- Create: `tests/fixtures/invalid_suite.yaml`

**Step 1: Create the fixture files**

`tests/fixtures/sample_suite.yaml`:

```yaml
name: python-backend-suite
description: Backend coding tasks for Python APIs
repo_url: https://github.com/example/backend-repo

tasks:
  - id: add-health-endpoint
    description: Add a /health GET endpoint that returns 200
    spec: |
      Add a /health endpoint to the Flask app that returns
      {"status": "ok"} with a 200 status code.
    validation_checks:
      - name: unit-tests
        command: pytest tests/test_health.py -v
        timeout_seconds: 60
      - name: build
        command: python -m py_compile app.py

  - id: add-user-model
    description: Create a User SQLAlchemy model
    spec: |
      Create a User model with id, username, email fields.
      Add a migration script.
    validation_checks:
      - name: unit-tests
        command: pytest tests/test_models.py -v
```

`tests/fixtures/invalid_suite.yaml`:

```yaml
name: bad-suite
# Missing required 'description' field
repo_url: https://github.com/example/repo
tasks: "not a list"
```

**Step 2: Write failing tests**

```python
# tests/test_suite.py
"""Tests for suite loading and validation."""

import pytest
from pathlib import Path
from tokenize_cli.suite import load_suite, validate_suite, SuiteLoadError
from tokenize_cli.models import SuiteDefinition

FIXTURES_DIR = Path(__file__).parent / "fixtures"


class TestLoadSuite:
    def test_load_valid_suite(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        assert isinstance(suite, SuiteDefinition)
        assert suite.name == "python-backend-suite"
        assert suite.description == "Backend coding tasks for Python APIs"
        assert suite.repo_url == "https://github.com/example/backend-repo"
        assert len(suite.tasks) == 2

    def test_load_task_details(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        task = suite.tasks[0]
        assert task.id == "add-health-endpoint"
        assert task.description == "Add a /health GET endpoint that returns 200"
        assert "Flask" in task.spec
        assert len(task.validation_checks) == 2
        assert task.validation_checks[0].name == "unit-tests"
        assert task.validation_checks[0].timeout_seconds == 60
        assert task.validation_checks[1].name == "build"
        assert task.validation_checks[1].timeout_seconds == 300  # default

    def test_load_nonexistent_file(self):
        with pytest.raises(SuiteLoadError, match="not found"):
            load_suite(Path("/nonexistent/suite.yaml"))

    def test_load_invalid_yaml(self, tmp_path: Path):
        bad_file = tmp_path / "bad.yaml"
        bad_file.write_text(": : : invalid yaml [")
        with pytest.raises(SuiteLoadError, match="[Pp]arse"):
            load_suite(bad_file)


class TestValidateSuite:
    def test_validate_valid_suite(self):
        suite = load_suite(FIXTURES_DIR / "sample_suite.yaml")
        errors = validate_suite(suite)
        assert errors == []

    def test_validate_missing_description(self):
        with pytest.raises(SuiteLoadError):
            load_suite(FIXTURES_DIR / "invalid_suite.yaml")

    def test_validate_empty_name(self):
        suite = SuiteDefinition(
            name="",
            description="A suite",
            repo_url="https://github.com/example/repo",
            tasks=[],
        )
        errors = validate_suite(suite)
        assert any("name" in e.lower() for e in errors)

    def test_validate_empty_tasks(self):
        suite = SuiteDefinition(
            name="empty-suite",
            description="A suite with no tasks",
            repo_url="https://github.com/example/repo",
            tasks=[],
        )
        errors = validate_suite(suite)
        assert any("task" in e.lower() for e in errors)

    def test_validate_task_missing_command(self):
        from tokenize_cli.models import TaskDefinition, ValidationCheck
        suite = SuiteDefinition(
            name="suite",
            description="A suite",
            repo_url="https://github.com/example/repo",
            tasks=[
                TaskDefinition(
                    id="task-1",
                    description="A task",
                    spec="Do something",
                    validation_checks=[
                        ValidationCheck(name="check", command=""),
                    ],
                ),
            ],
        )
        errors = validate_suite(suite)
        assert any("command" in e.lower() for e in errors)
```

**Step 3: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_suite.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 4: Implement suite loading**

```python
# src/tokenize_cli/suite.py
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
            checks.append(
                ValidationCheck(
                    name=check_raw["name"],
                    command=check_raw["command"],
                    timeout_seconds=check_raw.get("timeout_seconds", 300),
                )
            )

        tasks.append(
            TaskDefinition(
                id=task_raw["id"],
                description=task_raw["description"],
                spec=task_raw["spec"],
                validation_checks=checks,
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
```

**Step 5: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_suite.py -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/tokenize_cli/suite.py tests/test_suite.py tests/fixtures/sample_suite.yaml tests/fixtures/invalid_suite.yaml
git commit -m "feat: add YAML suite loading and validation"
```

---

## Task 6: Metrics Engine

**Files:**
- Create: `src/tokenize_cli/metrics.py`
- Create: `tests/test_metrics.py`

**Step 1: Write failing tests**

```python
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
from tokenize_cli.models import RunRecord, TokenUsage, ValidationResult


def _make_record(**overrides) -> RunRecord:
    defaults = dict(
        suite_name="suite",
        task_id="task-1",
        tool_name="claude-code",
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

    def test_no_validation_checks(self):
        record = _make_record(validation_results=[])
        score = compute_efficiency_score(record)
        assert score == 0.0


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
        assert "total_runs" in d
        assert "avg_total_tokens" in d
        assert "avg_completion_score" in d
        assert "avg_efficiency_score" in d
        assert "avg_tokens_per_loc" in d
        assert "avg_cost" in d
        assert "avg_fix_loop_overhead" in d
        assert "avg_planning_to_execution_ratio" in d
```

**Step 2: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_metrics.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement the metrics engine**

```python
# src/tokenize_cli/metrics.py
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


def compute_efficiency_score(record: RunRecord) -> float:
    """Completion score per million tokens.

    Formula: (completion_score / total_tokens) * 1_000_000
    Returns 0.0 if completion_score is 0 or no tokens used.
    """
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
    avg_completion_score: float
    avg_tokens_per_loc: float
    avg_efficiency_score: float
    avg_cost: float
    avg_fix_loop_overhead: Optional[float]
    avg_planning_to_execution_ratio: Optional[float]
    first_attempt_success_rate: float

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
            "first_attempt_success_rate": self.first_attempt_success_rate,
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
            avg_completion_score=0.0,
            avg_tokens_per_loc=0.0,
            avg_efficiency_score=0.0,
            avg_cost=0.0,
            avg_fix_loop_overhead=None,
            avg_planning_to_execution_ratio=None,
            first_attempt_success_rate=0.0,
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

    # First-attempt success: completion_score == 1.0
    first_attempt_successes = sum(1 for r in records if r.completion_score == 1.0)
    first_attempt_success_rate = first_attempt_successes / len(records)

    # For tokens_per_loc, filter out inf values for averaging
    finite_tpl = [t for t in tokens_per_loc if t != float("inf")]

    return Scorecard(
        total_runs=len(records),
        avg_total_tokens=_safe_avg(total_tokens),
        avg_input_tokens=_safe_avg(input_tokens),
        avg_output_tokens=_safe_avg(output_tokens),
        avg_completion_score=_safe_avg(completion_scores),
        avg_tokens_per_loc=_safe_avg(finite_tpl),
        avg_efficiency_score=_safe_avg(efficiency_scores),
        avg_cost=_safe_avg(costs),
        avg_fix_loop_overhead=_safe_avg_optional(fix_overheads),
        avg_planning_to_execution_ratio=_safe_avg_optional(planning_ratios),
        first_attempt_success_rate=first_attempt_success_rate,
    )
```

**Step 4: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_metrics.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/tokenize_cli/metrics.py tests/test_metrics.py
git commit -m "feat: add pure-function metrics computation engine with scorecard aggregation"
```

---

## Task 7: Benchmark Runner (Task Execution + Validation Orchestrator)

**Files:**
- Create: `src/tokenize_cli/runner.py`
- Create: `tests/test_runner.py`

**Step 1: Write failing tests**

```python
# tests/test_runner.py
"""Tests for benchmark runner (task execution and validation orchestration)."""

import subprocess
import pytest
from pathlib import Path
from unittest.mock import patch, MagicMock

from tokenize_cli.runner import (
    run_validation_checks,
    count_lines_changed,
    record_run,
)
from tokenize_cli.models import (
    TaskDefinition,
    ValidationCheck,
    ValidationResult,
    TokenUsage,
    RunRecord,
)


class TestRunValidationChecks:
    def test_all_checks_pass(self):
        checks = [
            ValidationCheck(name="test-a", command="echo ok", timeout_seconds=10),
            ValidationCheck(name="test-b", command="echo ok", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 2
        assert all(r.passed for r in results)
        assert all(r.exit_code == 0 for r in results)

    def test_failing_check(self):
        checks = [
            ValidationCheck(name="fail", command="exit 1", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 1
        assert results[0].passed is False
        assert results[0].exit_code == 1

    def test_mixed_results(self):
        checks = [
            ValidationCheck(name="pass", command="echo ok", timeout_seconds=10),
            ValidationCheck(name="fail", command="exit 1", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].passed is True
        assert results[1].passed is False

    def test_timeout_handling(self):
        checks = [
            ValidationCheck(name="slow", command="sleep 60", timeout_seconds=1),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert len(results) == 1
        assert results[0].passed is False

    def test_captures_stdout(self):
        checks = [
            ValidationCheck(name="output", command="echo hello", timeout_seconds=10),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert "hello" in results[0].stdout

    def test_captures_stderr(self):
        checks = [
            ValidationCheck(
                name="err",
                command="echo error >&2 && exit 1",
                timeout_seconds=10,
            ),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert "error" in results[0].stderr

    def test_runs_in_specified_cwd(self, tmp_path: Path):
        marker = tmp_path / "marker.txt"
        checks = [
            ValidationCheck(
                name="cwd-check",
                command=f"test -d {tmp_path}",
                timeout_seconds=10,
            ),
        ]
        results = run_validation_checks(checks, cwd=tmp_path)
        assert results[0].passed is True


class TestCountLinesChanged:
    def test_count_lines_in_diff(self, tmp_path: Path):
        """Test counting lines from a git diff."""
        # Set up a git repo with a change
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)

        # Initial commit
        (repo / "file.py").write_text("line1\nline2\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)

        # Store the initial commit as baseline
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo, capture_output=True, text=True,
        )
        baseline_sha = result.stdout.strip()

        # Make a change
        (repo / "file.py").write_text("line1\nline2\nline3\nline4\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add lines"], cwd=repo, capture_output=True)

        lines = count_lines_changed(repo, baseline_sha)
        assert lines == 2  # 2 lines added

    def test_count_zero_changes(self, tmp_path: Path):
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        result = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo, capture_output=True, text=True,
        )
        baseline_sha = result.stdout.strip()

        lines = count_lines_changed(repo, baseline_sha)
        assert lines == 0


class TestRecordRun:
    def test_creates_run_record(self):
        token_usage = TokenUsage(input_tokens=5000, output_tokens=3000)
        validation_results = [
            ValidationResult(
                check_name="tests", passed=True, exit_code=0, stdout="ok", stderr=""
            ),
        ]
        record = record_run(
            suite_name="my-suite",
            task_id="task-1",
            tool_name="claude-code",
            token_usage=token_usage,
            lines_changed=25,
            validation_results=validation_results,
            phases={"planning": TokenUsage(input_tokens=2000, output_tokens=1000)},
        )
        assert isinstance(record, RunRecord)
        assert record.suite_name == "my-suite"
        assert record.task_id == "task-1"
        assert record.tool_name == "claude-code"
        assert record.token_usage.total_tokens == 8000
        assert record.lines_changed == 25
        assert record.completion_score == 1.0
```

**Step 2: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_runner.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement the runner**

```python
# src/tokenize_cli/runner.py
"""Benchmark runner — executes validation checks and assembles run records."""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from tokenize_cli.models import (
    RunRecord,
    TokenUsage,
    ValidationCheck,
    ValidationResult,
)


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

    Uses git diff --stat to count changed lines.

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
    )
```

**Step 4: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_runner.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/tokenize_cli/runner.py tests/test_runner.py
git commit -m "feat: add benchmark runner with validation execution and line counting"
```

---

## Task 8: Report Generation

**Files:**
- Create: `src/tokenize_cli/report.py`
- Create: `tests/test_report.py`

**Step 1: Write failing tests**

```python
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
        first_attempt_success_rate=0.6,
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
            "avg_planning_to_execution_ratio", "first_attempt_success_rate",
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
```

**Step 2: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_report.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 3: Implement report generation**

```python
# src/tokenize_cli/report.py
"""Report generation — JSON and human-readable scorecards."""

from __future__ import annotations

import json

from rich.console import Console
from rich.table import Table

from tokenize_cli.metrics import Scorecard


def format_json_report(tool_name: str, scorecard: Scorecard) -> str:
    """Format a scorecard as a JSON string.

    Args:
        tool_name: The tool this scorecard is for.
        scorecard: The computed scorecard.

    Returns:
        Pretty-printed JSON string.
    """
    return json.dumps(
        {"tool_name": tool_name, "scorecard": scorecard.to_dict()},
        indent=2,
    )


def format_table_report(tool_name: str, scorecard: Scorecard) -> str:
    """Format a scorecard as a human-readable rich table string.

    Args:
        tool_name: The tool this scorecard is for.
        scorecard: The computed scorecard.

    Returns:
        String with formatted table output.
    """
    console = Console(record=True, width=80)
    table = Table(title=f"Scorecard: {tool_name}", show_lines=True)
    table.add_column("Metric", style="bold")
    table.add_column("Value", justify="right")

    table.add_row("Total Runs", str(scorecard.total_runs))
    table.add_row("Avg Total Tokens", f"{scorecard.avg_total_tokens:,.0f}")
    table.add_row("Avg Input Tokens", f"{scorecard.avg_input_tokens:,.0f}")
    table.add_row("Avg Output Tokens", f"{scorecard.avg_output_tokens:,.0f}")
    table.add_row(
        "Avg Completion Score",
        f"{scorecard.avg_completion_score * 100:.1f}%",
    )
    table.add_row("Avg Tokens/LOC", f"{scorecard.avg_tokens_per_loc:,.1f}")
    table.add_row(
        "Avg Efficiency Score",
        f"{scorecard.avg_efficiency_score:.2f}",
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
        "First-Attempt Success Rate",
        f"{scorecard.first_attempt_success_rate * 100:.1f}%",
    )

    console.print(table)
    return console.export_text()


def _fmt_optional_pct(value: float | None) -> str:
    """Format an optional float as a percentage or N/A."""
    if value is None:
        return "N/A"
    return f"{value * 100:.1f}%"


def format_comparison_report(
    scorecards: dict[str, Scorecard],
    output_format: str = "table",
) -> str:
    """Format a comparison of multiple tools' scorecards.

    Args:
        scorecards: Mapping of tool_name -> Scorecard.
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
    table = Table(title="Tool Comparison", show_lines=True)
    table.add_column("Metric", style="bold")
    for name in scorecards:
        table.add_column(name, justify="right")

    metrics = [
        ("Total Runs", lambda s: str(s.total_runs)),
        ("Avg Total Tokens", lambda s: f"{s.avg_total_tokens:,.0f}"),
        ("Avg Completion Score", lambda s: f"{s.avg_completion_score * 100:.1f}%"),
        ("Avg Tokens/LOC", lambda s: f"{s.avg_tokens_per_loc:,.1f}"),
        ("Avg Efficiency Score", lambda s: f"{s.avg_efficiency_score:.2f}"),
        ("Avg Cost", lambda s: f"${s.avg_cost:.2f}"),
        ("Fix-Loop Overhead", lambda s: _fmt_optional_pct(s.avg_fix_loop_overhead)),
        ("Planning/Exec Ratio", lambda s: _fmt_optional_pct(s.avg_planning_to_execution_ratio)),
        ("First-Attempt Success", lambda s: f"{s.first_attempt_success_rate * 100:.1f}%"),
    ]

    for metric_name, formatter in metrics:
        row = [metric_name] + [formatter(sc) for sc in scorecards.values()]
        table.add_row(*row)

    console.print(table)
    return console.export_text()
```

**Step 4: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_report.py -v`
Expected: All tests PASS

**Step 5: Commit**

```bash
git add src/tokenize_cli/report.py tests/test_report.py
git commit -m "feat: add report generation with JSON and rich table formats"
```

---

## Task 9: CLI Entry Point — Suite and Run Management Commands

**Files:**
- Create: `src/tokenize_cli/cli.py`
- Create: `tests/test_cli.py`
- Create: `tests/conftest.py`

**Step 1: Create shared test fixtures**

```python
# tests/conftest.py
"""Shared test fixtures."""

import pytest
from pathlib import Path
from click.testing import CliRunner

from tokenize_cli.db import Database


@pytest.fixture
def cli_runner() -> CliRunner:
    """Click CliRunner for testing CLI commands."""
    return CliRunner(mix_stderr=False)


@pytest.fixture
def db(tmp_path: Path) -> Database:
    """Fresh database in a temp directory."""
    return Database(tmp_path / "tokenize.db")


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    """Path for a fresh database."""
    return tmp_path / "tokenize.db"


@pytest.fixture
def sample_suite_path() -> Path:
    """Path to the sample suite fixture."""
    return Path(__file__).parent / "fixtures" / "sample_suite.yaml"
```

**Step 2: Write failing tests for the CLI**

```python
# tests/test_cli.py
"""Tests for CLI commands."""

import json
import pytest
from pathlib import Path
from click.testing import CliRunner
from unittest.mock import patch

from tokenize_cli.cli import main
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult


@pytest.fixture
def cli_runner() -> CliRunner:
    return CliRunner(mix_stderr=False)


class TestSuiteValidate:
    def test_validate_valid_suite(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(main, ["suite", "validate", str(sample_suite_path)])
        assert result.exit_code == 0
        assert "valid" in result.output.lower() or "ok" in result.output.lower()

    def test_validate_nonexistent_suite(self, cli_runner: CliRunner):
        result = cli_runner.invoke(main, ["suite", "validate", "/nonexistent.yaml"])
        assert result.exit_code != 0

    def test_validate_invalid_suite(self, cli_runner: CliRunner, tmp_path: Path):
        bad = tmp_path / "bad.yaml"
        bad.write_text("name: bad\n# missing fields")
        result = cli_runner.invoke(main, ["suite", "validate", str(bad)])
        assert result.exit_code != 0


class TestSuiteShow:
    def test_show_suite(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(main, ["suite", "show", str(sample_suite_path)])
        assert result.exit_code == 0
        assert "python-backend-suite" in result.output
        assert "add-health-endpoint" in result.output

    def test_show_suite_json(self, cli_runner: CliRunner, sample_suite_path: Path):
        result = cli_runner.invoke(
            main, ["suite", "show", str(sample_suite_path), "--format", "json"]
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert parsed["name"] == "python-backend-suite"


class TestRunRecord:
    def test_record_run_from_log(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run by providing a log file with token usage."""
        db_path = tmp_path / "test.db"
        log_file = tmp_path / "session.log"
        log_file.write_text(
            "Some output\nTotal input tokens: 10,000\nTotal output tokens: 5,000\n"
        )

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--tool", "claude-code",
                "--log-file", str(log_file),
                "--lines-changed", "42",
            ],
        )
        assert result.exit_code == 0
        assert "recorded" in result.output.lower() or "saved" in result.output.lower()

        # Verify it was actually saved
        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].token_usage.input_tokens == 10_000

    def test_record_run_manual_tokens(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording a run by providing token counts directly."""
        db_path = tmp_path / "test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--tool", "generic-tool",
                "--input-tokens", "8000",
                "--output-tokens", "4000",
                "--lines-changed", "30",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert runs[0].token_usage.input_tokens == 8000
        assert runs[0].token_usage.output_tokens == 4000


class TestRunList:
    def _seed_runs(self, db_path: Path) -> None:
        db = Database(db_path)
        for i in range(3):
            db.save_run(
                RunRecord(
                    suite_name="suite-a",
                    task_id=f"task-{i}",
                    tool_name="claude-code",
                    token_usage=TokenUsage(input_tokens=1000 * (i + 1), output_tokens=500 * (i + 1)),
                    lines_changed=10 * (i + 1),
                    validation_results=[],
                    phases={},
                )
            )

    def test_list_runs(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(main, ["run", "list", "--db", str(db_path)])
        assert result.exit_code == 0
        assert "task-0" in result.output
        assert "task-1" in result.output
        assert "task-2" in result.output

    def test_list_runs_filter_by_suite(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)
        db = Database(db_path)
        db.save_run(
            RunRecord(
                suite_name="suite-b",
                task_id="task-other",
                tool_name="aider",
                token_usage=TokenUsage(input_tokens=5000, output_tokens=2000),
                lines_changed=20,
                validation_results=[],
                phases={},
            )
        )

        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--suite", "suite-a"]
        )
        assert result.exit_code == 0
        assert "task-0" in result.output
        assert "task-other" not in result.output

    def test_list_runs_json(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--format", "json"]
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert len(parsed) == 3


class TestReport:
    def _seed_runs(self, db_path: Path) -> None:
        db = Database(db_path)
        for i in range(3):
            db.save_run(
                RunRecord(
                    suite_name="suite-a",
                    task_id=f"task-{i}",
                    tool_name="claude-code",
                    token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
                    lines_changed=100,
                    validation_results=[
                        ValidationResult(
                            check_name="tests",
                            passed=True,
                            exit_code=0,
                            stdout="ok",
                            stderr="",
                        ),
                    ],
                    phases={
                        "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
                        "implementation": TokenUsage(input_tokens=70_000, output_tokens=40_000),
                    },
                )
            )

    def test_report_for_tool(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--tool", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ],
        )
        assert result.exit_code == 0
        assert "claude-code" in result.output

    def test_report_json(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)

        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--tool", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        parsed = json.loads(result.output)
        assert parsed["tool_name"] == "claude-code"
        assert parsed["scorecard"]["total_runs"] == 3

    def test_report_compare(self, cli_runner: CliRunner, tmp_path: Path):
        db_path = tmp_path / "test.db"
        self._seed_runs(db_path)
        # Add runs for a second tool
        db = Database(db_path)
        db.save_run(
            RunRecord(
                suite_name="suite-a",
                task_id="task-0",
                tool_name="aider",
                token_usage=TokenUsage(input_tokens=200_000, output_tokens=100_000),
                lines_changed=80,
                validation_results=[
                    ValidationResult(check_name="tests", passed=True, exit_code=0, stdout="ok", stderr=""),
                ],
                phases={},
            )
        )

        result = cli_runner.invoke(
            main,
            [
                "report", "compare",
                "--db", str(db_path),
                "--tools", "claude-code,aider",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ],
        )
        assert result.exit_code == 0
        assert "claude-code" in result.output
        assert "aider" in result.output


class TestParsers:
    def test_list_parsers(self, cli_runner: CliRunner):
        result = cli_runner.invoke(main, ["parsers", "list"])
        assert result.exit_code == 0
        assert "claude-code" in result.output
```

**Step 3: Run tests to verify they fail**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_cli.py -v`
Expected: FAIL — `ModuleNotFoundError`

**Step 4: Implement the CLI**

```python
# src/tokenize_cli/cli.py
"""CLI entry point for tokenize."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import click

from tokenize_cli import __version__
from tokenize_cli.db import Database
from tokenize_cli.metrics import compute_scorecard
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult
from tokenize_cli.parsers import ParserRegistry
from tokenize_cli.report import (
    format_json_report,
    format_table_report,
    format_comparison_report,
)
from tokenize_cli.suite import load_suite, validate_suite, SuiteLoadError


DEFAULT_DB_PATH = Path.home() / ".tokenize" / "tokenize.db"


@click.group()
@click.version_option(version=__version__)
def main() -> None:
    """Tokenize — benchmark and compare token efficiency across AI coding tools."""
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
                        {"name": c.name, "command": c.command}
                        for c in t.validation_checks
                    ],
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
                click.echo(f"    Check: {check.name} -> {check.command}")


# ──────────────────────────────────────────────
#  Run commands
# ──────────────────────────────────────────────


@main.group()
def run() -> None:
    """Record and manage benchmark runs."""
    pass


@run.command("record")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite", "suite_name", required=True, help="Suite name")
@click.option("--task", "task_id", required=True, help="Task ID")
@click.option("--tool", "tool_name", required=True, help="Tool name (e.g. claude-code)")
@click.option("--log-file", type=click.Path(exists=True), default=None,
              help="Path to tool output log (parsed for token usage)")
@click.option("--input-tokens", type=int, default=None, help="Manual input token count")
@click.option("--output-tokens", type=int, default=None, help="Manual output token count")
@click.option("--lines-changed", type=int, required=True, help="Lines changed")
@click.option("--phase", multiple=True,
              help="Phase token data: 'name:input:output' (repeatable)")
def run_record(
    db_path: str,
    suite_name: str,
    task_id: str,
    tool_name: str,
    log_file: Optional[str],
    input_tokens: Optional[int],
    output_tokens: Optional[int],
    lines_changed: int,
    phase: tuple[str, ...],
) -> None:
    """Record a benchmark run with token usage data.

    Token usage can be provided either via a --log-file (parsed by the
    tool-specific parser) or via --input-tokens and --output-tokens directly.
    """
    # Resolve token usage
    if log_file:
        parser = ParserRegistry.get(tool_name)
        log_text = Path(log_file).read_text()
        token_usage = parser.parse(log_text)
        phases = parser.parse_phases(log_text)
    elif input_tokens is not None and output_tokens is not None:
        token_usage = TokenUsage(input_tokens=input_tokens, output_tokens=output_tokens)
        phases = {}
    else:
        raise click.ClickException(
            "Provide either --log-file or both --input-tokens and --output-tokens"
        )

    # Parse manual phase overrides
    for phase_str in phase:
        parts = phase_str.split(":")
        if len(parts) != 3:
            raise click.ClickException(
                f"Invalid phase format '{phase_str}'. Expected 'name:input:output'"
            )
        name, inp, out = parts
        phases[name] = TokenUsage(input_tokens=int(inp), output_tokens=int(out))

    record = RunRecord(
        suite_name=suite_name,
        task_id=task_id,
        tool_name=tool_name,
        token_usage=token_usage,
        lines_changed=lines_changed,
        validation_results=[],  # Validation runs separately via suite commands
        phases=phases,
    )

    _ensure_parent(Path(db_path))
    db = Database(Path(db_path))
    run_id = db.save_run(record)
    click.echo(f"Run recorded (ID: {run_id})")


@run.command("list")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--suite", "suite_name", default=None)
@click.option("--tool", "tool_name", default=None)
@click.option("--format", "fmt", type=click.Choice(["text", "json"]), default="text")
def run_list(db_path: str, suite_name: Optional[str], tool_name: Optional[str], fmt: str) -> None:
    """List recorded benchmark runs."""
    db = Database(Path(db_path))
    runs = db.list_runs(suite_name=suite_name, tool_name=tool_name)

    if fmt == "json":
        data = [
            {
                "run_id": r.run_id,
                "suite_name": r.suite_name,
                "task_id": r.task_id,
                "tool_name": r.tool_name,
                "total_tokens": r.token_usage.total_tokens,
                "lines_changed": r.lines_changed,
                "completion_score": r.completion_score,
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
            click.echo(
                f"  {r.run_id[:8]}  {r.suite_name}/{r.task_id}  "
                f"tool={r.tool_name}  tokens={r.token_usage.total_tokens:,}  "
                f"LOC={r.lines_changed}  score={r.completion_score:.0%}"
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
@click.option("--tool", "tool_name", required=True)
@click.option("--suite", "suite_name", default=None)
@click.option("--input-price", type=float, required=True,
              help="Input token price per million tokens (USD)")
@click.option("--output-price", type=float, required=True,
              help="Output token price per million tokens (USD)")
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
def report_scorecard(
    db_path: str,
    tool_name: str,
    suite_name: Optional[str],
    input_price: float,
    output_price: float,
    fmt: str,
) -> None:
    """Generate a scorecard for a specific tool."""
    db = Database(Path(db_path))
    runs = db.list_runs(suite_name=suite_name, tool_name=tool_name)

    if not runs:
        raise click.ClickException(f"No runs found for tool '{tool_name}'")

    scorecard = compute_scorecard(runs, input_price, output_price)

    if fmt == "json":
        click.echo(format_json_report(tool_name, scorecard))
    else:
        click.echo(format_table_report(tool_name, scorecard))


@report.command("compare")
@click.option("--db", "db_path", type=click.Path(), default=str(DEFAULT_DB_PATH))
@click.option("--tools", required=True,
              help="Comma-separated list of tool names to compare")
@click.option("--suite", "suite_name", default=None)
@click.option("--input-price", type=float, required=True)
@click.option("--output-price", type=float, required=True)
@click.option("--format", "fmt", type=click.Choice(["table", "json"]), default="table")
def report_compare(
    db_path: str,
    tools: str,
    suite_name: Optional[str],
    input_price: float,
    output_price: float,
    fmt: str,
) -> None:
    """Compare scorecards across multiple tools."""
    db = Database(Path(db_path))
    tool_names = [t.strip() for t in tools.split(",")]

    scorecards = {}
    for tool_name in tool_names:
        runs = db.list_runs(suite_name=suite_name, tool_name=tool_name)
        if runs:
            scorecards[tool_name] = compute_scorecard(runs, input_price, output_price)

    if not scorecards:
        raise click.ClickException("No runs found for any of the specified tools")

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
```

**Step 5: Run tests to verify they pass**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/test_cli.py -v`
Expected: All tests PASS

**Step 6: Commit**

```bash
git add src/tokenize_cli/cli.py tests/test_cli.py tests/conftest.py
git commit -m "feat: add CLI with suite, run, report, and parsers commands"
```

---

## Task 10: Full Integration Test and Smoke Test

**Files:**
- Create: `tests/test_integration.py`

**Step 1: Write the integration test**

This test exercises the complete flow: load a suite, record runs, generate a report.

```python
# tests/test_integration.py
"""End-to-end integration tests for the complete tokenize workflow."""

import json
import pytest
from pathlib import Path
from click.testing import CliRunner

from tokenize_cli.cli import main
from tokenize_cli.db import Database
from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult


@pytest.fixture
def cli_runner() -> CliRunner:
    return CliRunner(mix_stderr=False)


@pytest.fixture
def sample_suite_path() -> Path:
    return Path(__file__).parent / "fixtures" / "sample_suite.yaml"


class TestEndToEndWorkflow:
    """Tests the full workflow: validate suite -> record runs -> generate report."""

    def test_full_workflow(self, cli_runner: CliRunner, tmp_path: Path, sample_suite_path: Path):
        db_path = tmp_path / "integration.db"

        # Step 1: Validate the suite
        result = cli_runner.invoke(main, ["suite", "validate", str(sample_suite_path)])
        assert result.exit_code == 0

        # Step 2: Record multiple runs for the same tool
        for i in range(3):
            result = cli_runner.invoke(
                main,
                [
                    "run", "record",
                    "--db", str(db_path),
                    "--suite", "python-backend-suite",
                    "--task", f"add-health-endpoint",
                    "--tool", "claude-code",
                    "--input-tokens", str(80_000 + i * 20_000),
                    "--output-tokens", str(40_000 + i * 10_000),
                    "--lines-changed", str(50 + i * 10),
                ],
            )
            assert result.exit_code == 0

        # Step 3: Record runs for a second tool
        for i in range(2):
            result = cli_runner.invoke(
                main,
                [
                    "run", "record",
                    "--db", str(db_path),
                    "--suite", "python-backend-suite",
                    "--task", "add-health-endpoint",
                    "--tool", "aider",
                    "--input-tokens", str(150_000 + i * 30_000),
                    "--output-tokens", str(70_000 + i * 15_000),
                    "--lines-changed", str(60 + i * 5),
                ],
            )
            assert result.exit_code == 0

        # Step 4: List all runs
        result = cli_runner.invoke(
            main, ["run", "list", "--db", str(db_path), "--format", "json"]
        )
        assert result.exit_code == 0
        runs = json.loads(result.output)
        assert len(runs) == 5

        # Step 5: Generate scorecard for claude-code
        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--tool", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        report = json.loads(result.output)
        assert report["tool_name"] == "claude-code"
        assert report["scorecard"]["total_runs"] == 3

        # Step 6: Compare tools
        result = cli_runner.invoke(
            main,
            [
                "report", "compare",
                "--db", str(db_path),
                "--tools", "claude-code,aider",
                "--input-price", "3.0",
                "--output-price", "15.0",
            ],
        )
        assert result.exit_code == 0
        assert "claude-code" in result.output
        assert "aider" in result.output

    def test_log_file_based_recording(self, cli_runner: CliRunner, tmp_path: Path):
        """Test the flow using a log file for token extraction."""
        db_path = tmp_path / "log-test.db"
        log_file = tmp_path / "session.log"
        log_file.write_text(
            "Session output...\n"
            "Total input tokens: 95,000\n"
            "Total output tokens: 42,000\n"
        )

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--tool", "claude-code",
                "--log-file", str(log_file),
                "--lines-changed", "77",
            ],
        )
        assert result.exit_code == 0

        result = cli_runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--tool", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        assert result.exit_code == 0
        report = json.loads(result.output)
        assert report["scorecard"]["avg_total_tokens"] == 137_000

    def test_phase_recording(self, cli_runner: CliRunner, tmp_path: Path):
        """Test recording runs with phase breakdown data."""
        db_path = tmp_path / "phase-test.db"

        result = cli_runner.invoke(
            main,
            [
                "run", "record",
                "--db", str(db_path),
                "--suite", "test-suite",
                "--task", "task-1",
                "--tool", "generic-tool",
                "--input-tokens", "100000",
                "--output-tokens", "50000",
                "--lines-changed", "60",
                "--phase", "planning:30000:10000",
                "--phase", "implementation:70000:40000",
            ],
        )
        assert result.exit_code == 0

        db = Database(db_path)
        runs = db.list_runs()
        assert len(runs) == 1
        assert "planning" in runs[0].phases
        assert runs[0].phases["planning"].input_tokens == 30_000
        assert "implementation" in runs[0].phases
        assert runs[0].phases["implementation"].input_tokens == 70_000


class TestPerformanceSmokeTest:
    """Verify report generation performs acceptably with many runs."""

    def test_report_with_100_runs(self, tmp_path: Path):
        db_path = tmp_path / "perf.db"
        db = Database(db_path)

        for i in range(100):
            db.save_run(
                RunRecord(
                    suite_name="suite",
                    task_id=f"task-{i}",
                    tool_name="claude-code",
                    token_usage=TokenUsage(input_tokens=100_000, output_tokens=50_000),
                    lines_changed=50,
                    validation_results=[
                        ValidationResult(check_name="t", passed=True, exit_code=0, stdout="", stderr=""),
                    ],
                    phases={
                        "planning": TokenUsage(input_tokens=30_000, output_tokens=10_000),
                        "implementation": TokenUsage(input_tokens=70_000, output_tokens=40_000),
                    },
                )
            )

        runner = CliRunner(mix_stderr=False)
        import time
        start = time.monotonic()
        result = runner.invoke(
            main,
            [
                "report", "scorecard",
                "--db", str(db_path),
                "--tool", "claude-code",
                "--input-price", "3.0",
                "--output-price", "15.0",
                "--format", "json",
            ],
        )
        elapsed = time.monotonic() - start

        assert result.exit_code == 0
        assert elapsed < 5.0, f"Report generation took {elapsed:.1f}s (should be < 5s)"
```

**Step 2: Run all tests**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/ -v`
Expected: All tests PASS

**Step 3: Commit**

```bash
git add tests/test_integration.py
git commit -m "feat: add end-to-end integration tests and performance smoke test"
```

---

## Task 11: Final Polish — Help Text, Entry Point Verification, and Test Coverage

**Step 1: Verify the CLI entry point works**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m tokenize_cli.cli --help`
Expected: Help text with available commands (suite, run, report, parsers)

**Step 2: Verify the installed entry point works**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && pip install -e ".[dev]" && tokenize --help`
Expected: Same help text

**Step 3: Run full test suite with coverage**

Run: `cd /Users/giladneiger/clones/tokenize/.worktrees/tokenize-benchmark-cli && python3 -m pytest tests/ -v --cov=tokenize_cli --cov-report=term-missing`
Expected: All tests pass, coverage > 80%

**Step 4: Fix any coverage gaps**

If coverage is below 80%, add targeted tests for uncovered paths.

**Step 5: Final commit**

```bash
git add -A
git commit -m "chore: finalize project setup and verify full test coverage"
```
