# Methodology Rename and Richer Performance Scoring — Implementation Plan

> **For Claude:** REQUIRED SUB-SKILL: Use trycycle-executing to implement this plan task-by-task.

**Goal:** Two coordinated changes to tokenize-bench: (1) rename every occurrence of "tool" to "methodology" across the entire codebase — data models, DB schema, CLI flags, YAML format, reports, parsers, tests, and fixtures; (2) add richer performance scoring via weighted validation checks and an optional LLM-as-judge step that scores code quality after validation.

**Architecture:** Both changes land in a single cutover. The rename is mechanical but pervasive. The scoring changes add a `weight` field to `ValidationCheck`, modify `completion_score` to be weight-aware, add a `JudgeConfig` model and `run_judge` function, store judge scores in `RunRecord` and DB, and surface them in reports. No backward compatibility is maintained — this is a breaking change as confirmed by the user.

---

## Architectural Decisions

### Decision 1: Full rename from "tool" to "methodology" (breaking change)

**Why:** The user confirmed that the real comparison axis is between methodologies (trycycle, ralph-loop, raw claude), not between models or tools. "Tool" is misleading because the same tool (e.g., Claude Code) can be used with different methodologies. Renaming everywhere creates a clean, self-consistent domain language.

**Scope:** Every identifier, column, CLI flag, YAML key, display string, JSON key, variable name, docstring, and comment that uses "tool" in the domain-specific sense (i.e., referring to what is now a "methodology") must be renamed. The word "tool" when used generically (e.g., "AI coding tools" in module docstrings, or the `tool` function in Click internals) is left unchanged where it refers to the general concept rather than the specific domain entity.

**Rename mapping:**
- `tool_name` field/column/param → `methodology_name`
- `tool_commands` field/YAML key → `methodology_commands`
- `--tool` CLI flag → `--methodology`
- `--tools` CLI flag → `--methodologies`
- `tool_name` class attribute on parsers → `methodology_name`
- DB column `tool_name` → `methodology_name`
- DB index `idx_runs_tool` → `idx_runs_methodology`
- DB index `idx_runs_suite_tool` → `idx_runs_suite_methodology`
- Report JSON key `tool_name` → `methodology_name`
- Report table title "Scorecard: {tool}" → "Scorecard: {methodology}"
- Report comparison title "Tool Comparison" → "Methodology Comparison"
- All local variables named `tool_name` → `methodology_name`
- All function parameters named `tool_name` → `methodology_name`
- All test helper `_make_record()` default `tool_name=` → `methodology_name=`
- YAML fixture `tool_commands:` → `methodology_commands:`
- Docstrings referencing "tool" in the domain sense → "methodology"

**What stays "tool":** The word "tool" in generic Python/English contexts (e.g., "AI coding tools" in the top-level package docstring, "tools" when referring to external programs conceptually) may remain where it is clearly generic. However, within the CLI help text and user-facing strings, we consistently use "methodology" for the domain concept.

### Decision 2: Weighted validation checks — `weight` field on `ValidationCheck`

**Why:** Not all checks are equally important. A full test suite passing is more significant than a linter passing. Weights let suite authors express this. The default weight of 1.0 preserves backward compatibility for existing suite definitions that don't specify weights.

**Design:**
- `ValidationCheck` gains `weight: float = 1.0`
- `weight` is validated at parse time in `suite.py`: negative weights raise `SuiteLoadError`; zero weights are allowed
- `completion_score` formula changes from `passed / total` to `sum(weight_i * passed_i) / sum(weight_i)` where `passed_i` is 1 if passed else 0
- Edge case: if all weights are 0, `completion_score` returns `None` (division by zero → unmeasured)
- Edge case: if `validation_results` is empty, `completion_score` remains `None` (unchanged)
- `ValidationResult` gains `weight: float = 1.0` so the weight travels with the result after execution
- Weights are stored in the `validation_results_json` column in the DB (added to the JSON blob per result)
- YAML format: `weight` is an optional field on each validation check, defaults to 1.0

### Decision 3: LLM-as-judge — configurable shell command for code quality scoring

**Why:** Validation checks only measure pass/fail correctness. Code quality — readability, idiomatic patterns, adherence to the spec's spirit — requires human-like judgment. An LLM judge provides this as an automated, reproducible step.

**Design:**
- `JudgeConfig` dataclass: `command_template: str`, `timeout_seconds: int = 120`
- Default judge command template: `claude -p '{prompt}' --output-format json`
- The judge command is invoked after validation checks complete
- The judge receives a prompt containing: (1) the task spec, (2) the git diff of changes since baseline
- Judge is expected to return JSON: `{"completeness": <0-10>, "correctness": <0-10>, "code_quality": <0-10>}`
- `JudgeScores` dataclass: `completeness: float`, `correctness: float`, `code_quality: float`
- `RunRecord` gains `judge_scores: Optional[JudgeScores] = None`
- `RunRecord` does NOT gain `judge_config` — the config is execution-time only
- DB schema: new columns `judge_completeness REAL`, `judge_correctness REAL`, `judge_code_quality REAL` (all nullable)
- Scorecard gains `avg_judge_completeness`, `avg_judge_correctness`, `avg_judge_code_quality` (all `Optional[float]`)
- Reports display judge scores when present, "N/A" when absent
- CLI: `--judge-command` option on `run execute` and `run execute-suite` (optional; no judge if omitted)
- Error handling: `run_judge` returns `None` on any failure and appends warning strings to a `warnings` list that it returns alongside the result. The CLI layer is responsible for displaying these warnings via `click.echo(..., err=True)`. This keeps `runner.py` free of Click imports, consistent with the existing architecture where `runner.py` is a pure logic module with no presentation dependencies.
- Specific failure modes: command not found → `None` + warning, non-zero exit → `None` + warning, invalid JSON → `None` + warning, timeout → `None` + warning. Errors do NOT abort the run — the run is still recorded without judge scores.
- Score validation: parsed scores are validated to be in the 0-10 range. Values outside this range cause `run_judge` to return `None` with a warning, since they indicate a malformed judge response.
- `run record` gets `--judge-completeness`, `--judge-correctness`, `--judge-code-quality` options for manual recording
- The judge feature is entirely optional — if no `--judge-command` is provided, the step is skipped and `judge_scores` is `None`
- **Argument length caveat:** The prompt (spec + diff) is passed as a shell argument via `shlex.quote`. For very large diffs this could exceed OS argument length limits (~256KB on macOS). This is acceptable for the initial implementation because typical task diffs are well within limits, and the `claude -p` command expects the prompt as an argument. If this becomes a problem in practice, a future enhancement could write the prompt to a temp file.

### Decision 4: Judge prompt construction

**Why:** The judge needs both the spec (what was asked) and the diff (what was done) to score quality. The git diff is the most reliable representation of "what changed" and is already computed during execution.

**Design:**
- The prompt is assembled in `runner.py` as a new function `build_judge_prompt(spec: str, diff: str) -> str`
- Template:
  ```
  You are evaluating code changes made by an AI coding assistant against a task specification.

  ## Task Specification
  {spec}

  ## Code Changes (git diff)
  {diff}

  Score the changes on three dimensions, each from 0 to 10:
  - completeness: How fully does the implementation address the spec?
  - correctness: Is the implementation correct and free of bugs?
  - code_quality: Is the code clean, idiomatic, and well-structured?

  Return ONLY a JSON object with these three keys and numeric values. No other text.
  ```
- The `{prompt}` placeholder in the judge command template is replaced with the shell-quoted prompt (same `shlex.quote` pattern as spec substitution)

### Decision 5: DB schema migration strategy — recreate, no migration

**Why:** This is a breaking change. The user has no production data to preserve. The DB schema is dropped and recreated with the new column names. There is no migration path from the old schema.

**Implementation:** The `_init_schema` method in `Database` is updated with the new column names and new columns. Existing databases are incompatible and will need to be deleted.

### Decision 6: Parser `tool_name` → `methodology_name` class attribute

**Why:** The parser registry maps methodology names to parser classes. The class attribute that identifies which methodology a parser handles should be named `methodology_name` to match the domain language.

**Impact:** `TokenParser.tool_name` → `TokenParser.methodology_name`, `ClaudeCodeParser.tool_name` → `ClaudeCodeParser.methodology_name`, `ParserRegistry` references updated.

---

## Project Structure (Post-Change)

```
tokenize/
├── pyproject.toml
├── src/
│   └── tokenize_cli/
│       ├── __init__.py
│       ├── __main__.py
│       ├── cli.py                    # CLI — flags renamed, judge options added
│       ├── models.py                 # ValidationCheck.weight, JudgeScores, JudgeConfig, RunRecord.judge_scores
│       ├── db.py                     # Schema: methodology_name column, judge score columns
│       ├── suite.py                  # Parse weight field, reject negative weights
│       ├── runner.py                 # JudgeResult, run_judge(), build_judge_prompt(), get_git_diff()
│       ├── parsers/
│       │   ├── __init__.py           # Registry uses methodology_name
│       │   ├── base.py              # TokenParser.methodology_name
│       │   └── claude_code.py       # ClaudeCodeParser.methodology_name
│       ├── metrics.py               # Scorecard gains judge score averages
│       └── report.py                # Reports display judge scores
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   ├── sample_suite.yaml        # methodology_commands, weight fields
│   │   ├── claude_code_output.txt
│   │   └── invalid_suite.yaml
│   ├── test_models.py               # Weighted completion_score, JudgeScores
│   ├── test_db.py                   # methodology_name column, judge columns
│   ├── test_suite.py                # Weight parsing, negative weight rejection
│   ├── test_runner.py               # run_judge, build_judge_prompt
│   ├── test_parsers.py              # methodology_name attribute
│   ├── test_metrics.py              # Judge score averages in scorecard
│   ├── test_report.py               # Judge scores in report output
│   ├── test_cli.py                  # Renamed flags, judge options
│   └── test_integration.py          # End-to-end with new names and scoring
└── docs/
    └── plans/
        ├── 2026-03-19-tokenize-benchmark-cli.md
        ├── 2026-03-19-tokenize-benchmark-cli-test-plan.md
        └── 2026-03-20-methodology-rename-and-scoring.md
```

---

## Task 1: Data Models — Rename and Add Weight/Judge Fields

**Files:**
- Modify: `src/tokenize_cli/models.py`
- Modify: `tests/test_models.py`

### Step 1: Rename `tool_name` → `methodology_name` and `tool_commands` → `methodology_commands` in models

**In `models.py`:**

Replace `TaskDefinition.tool_commands` field and its docstring:
```python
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
```

Replace `RunRecord.tool_name` field:
```python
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
```

### Step 2: Add `weight` to `ValidationCheck` and `ValidationResult`

```python
@dataclass
class ValidationCheck:
    """A single validation check within a benchmark task."""

    name: str
    command: str
    timeout_seconds: int = 300
    weight: float = 1.0
```

```python
@dataclass
class ValidationResult:
    """Result of running a single validation check."""

    check_name: str
    passed: bool
    exit_code: int
    stdout: str
    stderr: str
    weight: float = 1.0
```

### Step 3: Add `JudgeScores` and `JudgeConfig` dataclasses

Add before `RunRecord`:
```python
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
```

### Step 4: Update `completion_score` property for weighted scoring

```python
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
```

### Step 5: Update tests in `test_models.py`

Rename all `tool_name=` → `methodology_name=` and `tool_commands=` → `methodology_commands=` in test helpers and assertions.

Add new tests:

```python
class TestValidationCheck:
    # ... existing tests ...

    def test_weight_default(self):
        check = ValidationCheck(name="test", command="echo ok")
        assert check.weight == 1.0

    def test_weight_custom(self):
        check = ValidationCheck(name="test", command="echo ok", weight=3.0)
        assert check.weight == 3.0

    def test_weight_zero(self):
        check = ValidationCheck(name="test", command="echo ok", weight=0.0)
        assert check.weight == 0.0


class TestRunRecord:
    # ... existing tests ...

    def test_completion_score_weighted(self):
        """Weighted checks: heavy check passes, light check fails."""
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="tests", passed=True, exit_code=0,
                                stdout="", stderr="", weight=3.0),
                ValidationResult(check_name="lint", passed=False, exit_code=1,
                                stdout="", stderr="", weight=1.0),
            ],
            phases={},
        )
        # 3.0 / (3.0 + 1.0) = 0.75
        assert record.completion_score == pytest.approx(0.75)

    def test_completion_score_all_zero_weights(self):
        """All-zero weights -> None (unmeasurable)."""
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[
                ValidationResult(check_name="a", passed=True, exit_code=0,
                                stdout="", stderr="", weight=0.0),
                ValidationResult(check_name="b", passed=False, exit_code=1,
                                stdout="", stderr="", weight=0.0),
            ],
            phases={},
        )
        assert record.completion_score is None

    def test_judge_scores(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
            judge_scores=JudgeScores(completeness=8.0, correctness=9.0, code_quality=7.5),
        )
        assert record.judge_scores.completeness == 8.0
        assert record.judge_scores.correctness == 9.0
        assert record.judge_scores.code_quality == 7.5

    def test_judge_scores_default_none(self):
        record = RunRecord(
            suite_name="my-suite",
            task_id="task-1",
            methodology_name="claude-code",
            token_usage=TokenUsage(input_tokens=100, output_tokens=100),
            lines_changed=10,
            validation_results=[],
            phases={},
        )
        assert record.judge_scores is None
```

**Tests:** Run `pytest tests/test_models.py` — all existing tests (updated with rename) plus new weight/judge tests must pass.

---

## Task 2: Database Schema — Rename Column, Add Judge Columns

**Files:**
- Modify: `src/tokenize_cli/db.py`
- Modify: `tests/test_db.py`

### Step 1: Update schema in `_init_schema`

```python
def _init_schema(self) -> None:
    self._conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS runs (
            run_id TEXT PRIMARY KEY,
            suite_name TEXT NOT NULL,
            task_id TEXT NOT NULL,
            methodology_name TEXT NOT NULL,
            input_tokens INTEGER NOT NULL,
            output_tokens INTEGER NOT NULL,
            lines_changed INTEGER NOT NULL,
            validation_results_json TEXT NOT NULL,
            phases_json TEXT NOT NULL,
            timestamp TEXT NOT NULL,
            duration_seconds REAL,
            judge_completeness REAL,
            judge_correctness REAL,
            judge_code_quality REAL
        );

        CREATE INDEX IF NOT EXISTS idx_runs_suite ON runs(suite_name);
        CREATE INDEX IF NOT EXISTS idx_runs_methodology ON runs(methodology_name);
        CREATE INDEX IF NOT EXISTS idx_runs_suite_methodology ON runs(suite_name, methodology_name);
        """
    )
    self._conn.commit()
```

### Step 2: Update `save_run` to write `methodology_name` and judge scores

Replace `tool_name` → `methodology_name` in INSERT statement. Add judge score columns to the INSERT.

For validation_results_json, include `weight` in each result's JSON blob:
```python
{
    "check_name": v.check_name,
    "passed": v.passed,
    "exit_code": v.exit_code,
    "stdout": v.stdout,
    "stderr": v.stderr,
    "weight": v.weight,
}
```

For judge scores, extract from `record.judge_scores` (or None):
```python
judge_completeness = record.judge_scores.completeness if record.judge_scores else None
judge_correctness = record.judge_scores.correctness if record.judge_scores else None
judge_code_quality = record.judge_scores.code_quality if record.judge_scores else None
```

### Step 3: Update `list_runs` parameter and query

Rename `tool_name` parameter → `methodology_name`. Update WHERE clause to use `methodology_name` column.

### Step 4: Update `_row_to_record` to read new columns

```python
# In _row_to_record:
# Read weight from each validation result JSON blob (default 1.0 for backward compat)
ValidationResult(
    check_name=v["check_name"],
    passed=v["passed"],
    exit_code=v["exit_code"],
    stdout=v["stdout"],
    stderr=v["stderr"],
    weight=v.get("weight", 1.0),
)

# Read judge scores
judge_scores = None
if row["judge_completeness"] is not None:
    judge_scores = JudgeScores(
        completeness=row["judge_completeness"],
        correctness=row["judge_correctness"],
        code_quality=row["judge_code_quality"],
    )

return RunRecord(
    run_id=row["run_id"],
    suite_name=row["suite_name"],
    task_id=row["task_id"],
    methodology_name=row["methodology_name"],
    # ... rest ...
    judge_scores=judge_scores,
)
```

### Step 5: Update tests in `test_db.py`

Rename all `tool_name=` → `methodology_name=` in `_make_record()` helpers and in filter calls (`db.list_runs(methodology_name=...)`).

Add tests:
- `test_save_and_load_judge_scores`: Save a record with `JudgeScores(8.0, 9.0, 7.5)`, load it, verify roundtrip.
- `test_save_and_load_no_judge_scores`: Save a record without judge scores, load it, verify `judge_scores is None`.
- `test_save_and_load_validation_weight`: Save a record with weighted validation results, load it, verify weights roundtrip.
- `test_list_runs_by_methodology`: Rename existing `test_list_runs_by_tool`.

**Tests:** Run `pytest tests/test_db.py` — all pass.

---

## Task 3: Suite Loading — Parse Weights, Reject Negative Weights, Rename YAML Key

**Files:**
- Modify: `src/tokenize_cli/suite.py`
- Modify: `tests/test_suite.py`
- Modify: `tests/fixtures/sample_suite.yaml`
- Modify: `tests/fixtures/invalid_suite.yaml` (no changes needed — it tests missing fields, not tool-specific ones)

### Step 1: Rename `tool_commands` to `methodology_commands` in YAML parsing

In `load_suite`, rename the YAML key from `tool_commands` to `methodology_commands`:

```python
# Parse methodology_commands — optional mapping of methodology_name -> shell command
methodology_commands: dict[str, str] = {}
if "methodology_commands" in task_raw:
    raw_mc = task_raw["methodology_commands"]
    if not isinstance(raw_mc, dict):
        raise SuiteLoadError(
            f"Task {i} 'methodology_commands' must be a mapping"
        )
    for methodology_name, cmd in raw_mc.items():
        if not isinstance(cmd, str):
            raise SuiteLoadError(
                f"Task {i}, methodology_commands['{methodology_name}'] must be a string"
            )
        methodology_commands[methodology_name] = cmd
```

Also update the variable name `tool_name` in the loop to `methodology_name`.

### Step 2: Parse `weight` from validation checks

In the validation check parsing loop, add weight parsing with validation:
```python
weight = check_raw.get("weight", 1.0)
if not isinstance(weight, (int, float)):
    raise SuiteLoadError(
        f"Task {i}, check {j} 'weight' must be a number"
    )
if weight < 0:
    raise SuiteLoadError(
        f"Task {i}, check {j} 'weight' must not be negative (got {weight})"
    )
checks.append(
    ValidationCheck(
        name=check_raw["name"],
        command=check_raw["command"],
        timeout_seconds=check_raw.get("timeout_seconds", 300),
        weight=float(weight),
    )
)
```

### Step 3: Update `sample_suite.yaml` fixture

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
        weight: 3.0
      - name: build
        command: python -m py_compile app.py
    methodology_commands:
      claude-code: "claude -p {spec} --output-format text"
      aider: "aider --message {spec}"

  - id: add-user-model
    description: Create a User SQLAlchemy model
    spec: |
      Create a User model with id, username, email fields.
      Add a migration script.
    validation_checks:
      - name: unit-tests
        command: pytest tests/test_models.py -v
    methodology_commands:
      claude-code: "claude -p {spec} --output-format text"
```

### Step 4: Update tests in `test_suite.py`

Rename test assertions: `task.tool_commands` → `task.methodology_commands`, `"claude-code" in task.tool_commands` → `"claude-code" in task.methodology_commands`.

Add tests:
- `test_load_validation_check_weight`: Load sample suite, verify first task's first check has weight 3.0, second check has default weight 1.0.
- `test_load_rejects_negative_weight`: Create a temp YAML with `weight: -1.0`, expect `SuiteLoadError`.
- `test_load_weight_zero_allowed`: Create a temp YAML with `weight: 0.0`, expect no error.

**Tests:** Run `pytest tests/test_suite.py` — all pass.

---

## Task 4: Parser System — Rename `tool_name` to `methodology_name`

**Files:**
- Modify: `src/tokenize_cli/parsers/base.py`
- Modify: `src/tokenize_cli/parsers/claude_code.py`
- Modify: `src/tokenize_cli/parsers/__init__.py`
- Modify: `tests/test_parsers.py`

### Step 1: Rename in `base.py`

```python
class TokenParser(ABC):
    """Abstract base class for methodology-specific token parsers."""

    methodology_name: str  # Must be set by subclasses

    @abstractmethod
    def parse(self, log_text: str) -> TokenUsage:
        """Parse total token usage from methodology output."""
        ...
```

### Step 2: Rename in `claude_code.py`

```python
class ClaudeCodeParser(TokenParser):
    """Parses token usage from Claude Code CLI output."""

    methodology_name = "claude-code"
    # ... rest unchanged
```

### Step 3: Rename in `__init__.py` (ParserRegistry)

```python
class ParserRegistry:
    """Registry of available token parsers, keyed by methodology name."""

    _registry: dict[str, Type[TokenParser]] = {}

    @classmethod
    def register(cls, parser_class: Type[TokenParser]) -> None:
        """Register a parser class by its methodology_name."""
        cls._registry[parser_class.methodology_name] = parser_class

    @classmethod
    def get(cls, methodology_name: str) -> TokenParser:
        """Get an instantiated parser for the given methodology.

        Raises:
            KeyError: If no parser is registered for the methodology name.
        """
        if methodology_name not in cls._registry:
            raise KeyError(
                f"No parser registered for methodology '{methodology_name}'. "
                f"Available: {list(cls._registry.keys())}"
            )
        return cls._registry[methodology_name]()

    @classmethod
    def list_available(cls) -> list[str]:
        """List all registered methodology names."""
        return sorted(cls._registry.keys())
```

### Step 4: Update tests in `test_parsers.py`

- `test_tool_name` → `test_methodology_name`: `assert ClaudeCodeParser.methodology_name == "claude-code"`
- Custom parser test: `tool_name = "my-custom-tool"` → `methodology_name = "my-custom-tool"`
- Registry test: `ParserRegistry.get("no-such-tool")` error message will say "methodology" now — update match string.

**Tests:** Run `pytest tests/test_parsers.py` — all pass.

---

## Task 5: Runner — Rename, Add Judge Execution

**Files:**
- Modify: `src/tokenize_cli/runner.py`
- Modify: `tests/test_runner.py`

### Step 1: Rename all `tool_name` parameters to `methodology_name`

In `execute_tool` → rename function to `execute_methodology`:
```python
def execute_methodology(
    task: TaskDefinition,
    methodology_name: str,
    cwd: Path,
    timeout_seconds: int = 600,
) -> ExecutionResult:
```

Update error messages to say "methodology" instead of "tool":
```python
if methodology_name not in task.methodology_commands:
    raise ValueError(
        f"No methodology command defined for '{methodology_name}' in task '{task.id}'. "
        f"Available methodologies: {list(task.methodology_commands.keys())}"
    )
```

Update `command_template = task.methodology_commands[methodology_name]`.

In `record_run`, rename `tool_name` parameter to `methodology_name` and add `judge_scores`:
```python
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
```

Update the `RunRecord(...)` constructor inside `record_run` to pass `judge_scores` through:
```python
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
```

### Step 2: Update `run_validation_checks` to propagate weights

```python
def run_validation_checks(
    checks: list[ValidationCheck],
    cwd: Optional[Path],
) -> list[ValidationResult]:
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
```

### Step 3: Add `build_judge_prompt`, `run_judge`, and `JudgeResult` to runner.py

**Architectural note:** `runner.py` currently has no dependency on Click, and this must stay that way. The runner is a logic/domain module; presentation concerns (printing warnings) belong in the CLI layer. Therefore `run_judge` returns a `JudgeResult` dataclass containing both the optional scores and a list of warning strings. The CLI layer is responsible for displaying these warnings.

```python
import json
from tokenize_cli.models import JudgeConfig, JudgeScores


@dataclass
class JudgeResult:
    """Result of running the LLM judge."""

    scores: Optional[JudgeScores]
    warnings: list[str]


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
    except FileNotFoundError:
        return JudgeResult(scores=None, warnings=["Judge command not found, skipping judge step"])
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
```

Note: `run_judge` imports only `json` at module level (already in stdlib). It does NOT import `click` — all warnings are returned as data, and the CLI layer in `cli.py` is responsible for printing them via `click.echo(..., err=True)`. This preserves the clean separation where `runner.py` is a pure logic module.

### Step 4: Update tests in `test_runner.py`

Rename:
- `execute_tool` imports and calls → `execute_methodology`
- All `tool_name=` kwargs → `methodology_name=`
- All `tool_commands=` → `methodology_commands=`
- Error match strings: `"No tool command"` → `"No methodology command"`

Add new imports: `from tokenize_cli.runner import build_judge_prompt, run_judge, get_git_diff, JudgeResult`
Add new imports: `from tokenize_cli.models import JudgeConfig, JudgeScores`
Add `import subprocess` if not already present (needed for `TestGetGitDiff` setup).

Add new tests:

```python
class TestBuildJudgePrompt:
    def test_contains_spec_and_diff(self):
        prompt = build_judge_prompt("Add a login endpoint", "diff --git a/app.py...")
        assert "Add a login endpoint" in prompt
        assert "diff --git a/app.py..." in prompt
        assert "completeness" in prompt
        assert "correctness" in prompt
        assert "code_quality" in prompt

    def test_prompt_is_string(self):
        prompt = build_judge_prompt("spec", "diff")
        assert isinstance(prompt, str)


class TestRunJudge:
    def test_successful_judge(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 8, \"correctness\": 9, \"code_quality\": 7}'",
            timeout_seconds=10,
        )
        # Note: the command ignores {prompt} and just echoes JSON
        result = run_judge(config, "spec", "diff")
        assert result.scores is not None
        assert result.warnings == []
        assert result.scores.completeness == 8.0
        assert result.scores.correctness == 9.0
        assert result.scores.code_quality == 7.0

    def test_judge_invalid_json(self):
        config = JudgeConfig(
            command_template="echo 'not json'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "invalid JSON" in result.warnings[0]

    def test_judge_nonzero_exit(self):
        config = JudgeConfig(
            command_template="exit 1",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1

    def test_judge_timeout(self):
        config = JudgeConfig(
            command_template="sleep 60",
            timeout_seconds=1,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "timed out" in result.warnings[0].lower()

    def test_judge_missing_fields(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 8}'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1

    def test_judge_score_out_of_range(self):
        config = JudgeConfig(
            command_template="echo '{\"completeness\": 15, \"correctness\": 9, \"code_quality\": 7}'",
            timeout_seconds=10,
        )
        result = run_judge(config, "spec", "diff")
        assert result.scores is None
        assert len(result.warnings) == 1
        assert "outside 0-10 range" in result.warnings[0]


class TestGetGitDiff:
    def test_returns_diff_text(self, tmp_path: Path):
        """get_git_diff returns the diff between baseline and HEAD."""
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        baseline = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
        ).stdout.strip()
        (repo / "file.py").write_text("line1\nline2\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "add line"], cwd=repo, capture_output=True)
        diff = get_git_diff(repo, baseline)
        assert "+line2" in diff

    def test_returns_empty_for_no_changes(self, tmp_path: Path):
        """get_git_diff returns empty string when HEAD matches baseline."""
        repo = tmp_path / "repo"
        repo.mkdir()
        subprocess.run(["git", "init"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@test.com"], cwd=repo, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=repo, capture_output=True)
        (repo / "file.py").write_text("line1\n")
        subprocess.run(["git", "add", "."], cwd=repo, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init"], cwd=repo, capture_output=True)
        baseline = subprocess.run(
            ["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True
        ).stdout.strip()
        diff = get_git_diff(repo, baseline)
        assert diff.strip() == ""


class TestRunValidationChecksWeight:
    def test_weight_propagated(self):
        checks = [
            ValidationCheck(name="heavy", command="echo ok", timeout_seconds=10, weight=3.0),
            ValidationCheck(name="light", command="echo ok", timeout_seconds=10, weight=1.0),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].weight == 3.0
        assert results[1].weight == 1.0

    def test_weight_propagated_on_timeout(self):
        checks = [
            ValidationCheck(name="slow", command="sleep 60", timeout_seconds=1, weight=5.0),
        ]
        results = run_validation_checks(checks, cwd=None)
        assert results[0].weight == 5.0
        assert results[0].passed is False
```

**Tests:** Run `pytest tests/test_runner.py` — all pass.

---

## Task 6: Metrics — Add Judge Score Averages to Scorecard

**Files:**
- Modify: `src/tokenize_cli/metrics.py`
- Modify: `tests/test_metrics.py`

### Step 1: Add judge fields to `Scorecard`

```python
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
```

### Step 2: Update `to_dict` to include judge fields

Add to the returned dict:
```python
"avg_judge_completeness": self.avg_judge_completeness,
"avg_judge_correctness": self.avg_judge_correctness,
"avg_judge_code_quality": self.avg_judge_code_quality,
```

### Step 3: Update `compute_scorecard` to compute judge averages

At the end of `compute_scorecard`, before the return:
```python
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
```

In the Scorecard constructor, add:
```python
avg_judge_completeness=_safe_avg(judge_completeness_vals) if judge_completeness_vals else None,
avg_judge_correctness=_safe_avg(judge_correctness_vals) if judge_correctness_vals else None,
avg_judge_code_quality=_safe_avg(judge_quality_vals) if judge_quality_vals else None,
```

Also update the empty-records Scorecard to include the three new `None` fields.

### Step 4: Rename `tool_name=` in `_make_record()` helper in test_metrics.py

Change `tool_name="claude-code"` → `methodology_name="claude-code"` in the test helper.

### Step 5: Add judge tests in `test_metrics.py`

```python
class TestScorecard:
    # ... existing tests, with to_dict expected_keys updated to include judge keys ...

    def test_scorecard_with_judge_scores(self):
        from tokenize_cli.models import JudgeScores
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
        from tokenize_cli.models import JudgeScores
        r1 = _make_record(judge_scores=JudgeScores(8.0, 9.0, 7.0))
        r2 = _make_record()  # no judge_scores
        scorecard = compute_scorecard(
            [r1, r2],
            input_price_per_mtok=3.0,
            output_price_per_mtok=15.0,
        )
        # Average only over runs that have scores
        assert scorecard.avg_judge_completeness == pytest.approx(8.0)
```

Update `test_scorecard_to_dict` to expect 15 keys (12 existing + 3 judge).

**Tests:** Run `pytest tests/test_metrics.py` — all pass.

---

## Task 7: Reports — Rename, Add Judge Scores Display

**Files:**
- Modify: `src/tokenize_cli/report.py`
- Modify: `tests/test_report.py`

### Step 1: Rename in report functions

`format_json_report`:
```python
def format_json_report(methodology_name: str, scorecard: Scorecard) -> str:
    return json.dumps(
        {"methodology_name": methodology_name, "scorecard": scorecard.to_dict()},
        indent=2,
    )
```

`format_table_report`:
```python
def format_table_report(methodology_name: str, scorecard: Scorecard) -> str:
    # ...
    table = Table(title=f"Scorecard: {methodology_name}", show_lines=True)
```

`format_comparison_report`:
```python
table = Table(title="Methodology Comparison", show_lines=True)
```

### Step 2: Add judge scores to table report

After the "Avg Duration" row in `format_table_report`:
```python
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
```

Add helper:
```python
def _fmt_optional_score(value: Optional[float]) -> str:
    """Format an optional score (0-10) or N/A."""
    if value is None:
        return "N/A"
    return f"{value:.1f}/10"
```

### Step 3: Add judge scores to comparison report

Add three new rows to the metrics list in `format_comparison_report`:
```python
("Avg Judge: Completeness", lambda s: _fmt_optional_score(s.avg_judge_completeness)),
("Avg Judge: Correctness", lambda s: _fmt_optional_score(s.avg_judge_correctness)),
("Avg Judge: Code Quality", lambda s: _fmt_optional_score(s.avg_judge_code_quality)),
```

### Step 4: Update tests in `test_report.py`

Rename all `tool_name` references → `methodology_name`:
- `format_json_report("claude-code", ...)` stays the same (parameter is now `methodology_name`)
- Assertions: `parsed["tool_name"]` → `parsed["methodology_name"]`
- `_make_scorecard()` gains default `avg_judge_completeness=None, avg_judge_correctness=None, avg_judge_code_quality=None`

Add tests:
- `test_json_report_includes_judge_scores`: Create scorecard with judge scores, verify they appear in JSON.
- `test_table_report_includes_judge_scores`: Create scorecard with judge scores, verify "/10" appears in output.
- `test_judge_scores_na_when_none`: Create scorecard without judge scores, verify "N/A" appears.

**Tests:** Run `pytest tests/test_report.py` — all pass.

---

## Task 8: CLI — Rename Flags, Add Judge Options

**Files:**
- Modify: `src/tokenize_cli/cli.py`
- Modify: `tests/test_cli.py`

### Step 1: Rename all CLI flags and variables

Global renames in `cli.py`:
- `--tool` → `--methodology` (Click option name stays `methodology_name` for the Python param)
- `--tools` → `--methodologies`
- All local variables `tool_name` → `methodology_name`
- All calls to `execute_tool()` → `execute_methodology()`
- All calls to `db.list_runs(tool_name=...)` → `db.list_runs(methodology_name=...)`
- All calls to `record_run(tool_name=...)` → `record_run(methodology_name=...)`
- CLI display messages: `f"Executing {tool_name}"` → `f"Executing {methodology_name}"`
- Help text and error messages: references to "tool" → "methodology" (e.g., `"No runs found for tool"` → `"No runs found for methodology"`, `"No parser registered for tool"` → `"No parser registered for methodology"`, etc.)
- Update import block: `execute_tool` → `execute_methodology`, add `run_judge`, `get_git_diff` from `tokenize_cli.runner`
- Add `JudgeScores` to `from tokenize_cli.models import ...`

Specific renames by command:

**`run execute`:**
```python
@click.option("--methodology", "methodology_name", required=True,
              help="Methodology name (must match a key in the task's methodology_commands)")
```

**`run execute-suite`:**
```python
@click.option("--methodology", "methodology_name", required=True,
              help="Methodology name (must match a key in each task's methodology_commands)")
```

**`run record`:**
```python
@click.option("--methodology", "methodology_name", required=True, help="Methodology name (e.g. claude-code)")
```

**`run list`:**
```python
@click.option("--methodology", "methodology_name", default=None)
```

**`report scorecard`:**
```python
@click.option("--methodology", "methodology_name", required=True)
```

**`report compare`:**
```python
@click.option("--methodologies", required=True,
              help="Comma-separated list of methodology names to compare")
```

In `report_compare`, rename `tools` → `methodologies` variable:
```python
methodology_names = [m.strip() for m in methodologies.split(",")]
```

### Step 2: Add `--judge-command` to `run execute` and `run execute-suite`

Add the same Click option to both commands:
```python
@click.option("--judge-command", default=None,
              help="Shell command template for LLM judge (use {prompt} placeholder). "
                   "If omitted, judge step is skipped.")
```

**In `run_execute` function body** — after validation checks and line counting, if `judge_command` is provided:
```python
if judge_command:
    from tokenize_cli.models import JudgeConfig
    judge_config = JudgeConfig(command_template=judge_command)
    diff = get_git_diff(repo, baseline_sha)
    judge_result = run_judge(judge_config, task.spec, diff)
    judge_scores = judge_result.scores
    for warning in judge_result.warnings:
        click.echo(f"  WARNING: {warning}", err=True)
else:
    judge_scores = None
```

Pass `judge_scores` to `record_run(...)`.

**In `run_execute_suite` function body** — the same judge logic applies per-task inside the task loop. After validation checks and line counting for each task, add:
```python
            # Run judge (if configured)
            judge_scores = None
            if judge_command:
                from tokenize_cli.models import JudgeConfig
                judge_config = JudgeConfig(command_template=judge_command)
                diff = get_git_diff(repo, baseline_sha)
                judge_result = run_judge(judge_config, task.spec, diff)
                judge_scores = judge_result.scores
                for warning in judge_result.warnings:
                    click.echo(f"  WARNING: {warning}", err=True)
```

Pass `judge_scores` to `record_run(...)` within the per-task loop. Also update the per-task summary log line to include judge scores when present:
```python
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
```

Add `judge_command` to the `run_execute_suite` function signature (it comes from the Click option).

### Step 3: Add manual judge score options to `run record`

```python
@click.option("--judge-completeness", type=float, default=None,
              help="Manual judge completeness score (0-10)")
@click.option("--judge-correctness", type=float, default=None,
              help="Manual judge correctness score (0-10)")
@click.option("--judge-code-quality", type=float, default=None,
              help="Manual judge code quality score (0-10)")
```

Add `judge_completeness`, `judge_correctness`, `judge_code_quality` to the function signature.

In the function body, before building the `RunRecord`:
```python
judge_scores = None
if any(s is not None for s in [judge_completeness, judge_correctness, judge_code_quality]):
    if not all(s is not None for s in [judge_completeness, judge_correctness, judge_code_quality]):
        raise click.ClickException(
            "All three judge scores must be provided together: "
            "--judge-completeness, --judge-correctness, --judge-code-quality"
        )
    judge_scores = JudgeScores(
        completeness=judge_completeness,
        correctness=judge_correctness,
        code_quality=judge_code_quality,
    )
```

Update the `RunRecord(...)` constructor in `run_record` to include `judge_scores`:
```python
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
```

Add `JudgeScores` to the import block: `from tokenize_cli.models import TokenUsage, RunRecord, ValidationResult, JudgeScores`.

### Step 4: Update `run list` JSON output

Replace `"tool_name"` key → `"methodology_name"`:
```python
"methodology_name": r.methodology_name,
```

And in text mode:
```python
f"methodology={r.methodology_name}  tokens=..."
```

### Step 5: Update `suite show` text and JSON output

Text output — rename "Tool" to "Methodology" and include weight:
```python
if task.methodology_commands:
    for methodology, cmd in task.methodology_commands.items():
        click.echo(f"    Methodology [{methodology}]: {cmd}")
for check in task.validation_checks:
    weight_str = f" (weight: {check.weight})" if check.weight != 1.0 else ""
    click.echo(f"    Check: {check.name} -> {check.command}{weight_str}")
```

JSON output — include weight in validation checks and rename key:
```python
"validation_checks": [
    {"name": c.name, "command": c.command, "weight": c.weight}
    for c in t.validation_checks
],
"methodology_commands": t.methodology_commands,
```

### Step 6: Update main group docstring

```python
"""Tokenize — benchmark and compare token efficiency across AI coding methodologies."""
```

### Step 7: Update tests in `test_cli.py`

Rename all CLI invocations:
- `"--tool", "..."` → `"--methodology", "..."`
- `"--tools", "..."` → `"--methodologies", "..."`
- Assertions checking `tool=` in output → `methodology=`
- `tool_name=` in RunRecord constructors → `methodology_name=`
- YAML in test fixtures: `tool_commands:` → `methodology_commands:`
- JSON assertions: `parsed["tool_name"]` → `parsed["methodology_name"]`

Add tests for judge CLI options:
- `test_record_with_judge_scores`: Provide all three `--judge-*` flags, verify stored in DB.
- `test_record_partial_judge_scores_rejected`: Provide only `--judge-completeness` without others, expect error.
- `test_execute_without_judge_command`: Verify execution works without `--judge-command` and judge_scores is None.

**Tests:** Run `pytest tests/test_cli.py` — all pass.

---

## Task 9: Integration Tests — Full Rename and New Features

**Files:**
- Modify: `tests/test_integration.py`

### Step 1: Rename all occurrences

- `"--tool"` → `"--methodology"`
- `"--tools"` → `"--methodologies"`
- `tool_name=` → `methodology_name=`
- `tool_commands:` in YAML strings → `methodology_commands:`
- `parsed["tool_name"]` → `parsed["methodology_name"]`

### Step 2: Add integration test for weighted scoring

```python
def test_weighted_validation_scoring(self, cli_runner: CliRunner, tmp_path: Path):
    """Test that weighted validation checks produce correct completion scores."""
    db_path = tmp_path / "weight.db"

    result = cli_runner.invoke(
        main,
        [
            "run", "record",
            "--db", str(db_path),
            "--suite", "test-suite",
            "--task", "task-1",
            "--methodology", "test-method",
            "--input-tokens", "5000",
            "--output-tokens", "3000",
            "--lines-changed", "20",
            "--validation-result", "heavy-test:pass",
            "--validation-result", "light-lint:fail",
        ],
    )
    assert result.exit_code == 0
    # Note: manual validation results via CLI don't carry weights (weight=1.0 default)
    # This tests that the flow works; weight propagation is tested at unit level
```

### Step 3: Add integration test for judge scores via manual recording

```python
def test_manual_judge_score_recording(self, cli_runner: CliRunner, tmp_path: Path):
    """Test recording and reporting judge scores via manual entry."""
    db_path = tmp_path / "judge.db"

    result = cli_runner.invoke(
        main,
        [
            "run", "record",
            "--db", str(db_path),
            "--suite", "test-suite",
            "--task", "task-1",
            "--methodology", "test-method",
            "--input-tokens", "5000",
            "--output-tokens", "3000",
            "--lines-changed", "20",
            "--judge-completeness", "8.0",
            "--judge-correctness", "9.0",
            "--judge-code-quality", "7.5",
        ],
    )
    assert result.exit_code == 0

    # Verify in scorecard
    result = cli_runner.invoke(
        main,
        [
            "report", "scorecard",
            "--db", str(db_path),
            "--methodology", "test-method",
            "--input-price", "3.0",
            "--output-price", "15.0",
            "--format", "json",
        ],
    )
    assert result.exit_code == 0
    report = json.loads(result.output)
    assert report["scorecard"]["avg_judge_completeness"] == 8.0
    assert report["scorecard"]["avg_judge_correctness"] == 9.0
    assert report["scorecard"]["avg_judge_code_quality"] == 7.5
```

**Tests:** Run `pytest tests/test_integration.py` — all pass.

---

## Task 10: Final Verification and Docstring Cleanup

**Files:**
- Modify: `src/tokenize_cli/__init__.py`
- Verify: all files

### Step 1: Update package docstring

```python
"""Tokenize — benchmark and compare token efficiency across AI coding methodologies."""
```

### Step 2: Run full test suite

```bash
pytest tests/ -v --tb=short
```

All 139+ tests (existing updated + new) must pass.

### Step 3: Verify no stale "tool" references in domain context

Search the codebase for remaining occurrences of `tool_name`, `tool_commands`, `--tool`, `--tools` (as CLI flags), and `"Tool "` (in display strings) to confirm the rename is complete. Generic uses of "tool" (e.g., "AI coding tools" in docstrings describing the general concept) are acceptable and should not be renamed.

---

## Execution Order and Dependencies

```
Task 1 (models) ← no dependencies
Task 2 (db) ← depends on Task 1 (imports models)
Task 3 (suite) ← depends on Task 1 (imports models)
Task 4 (parsers) ← no dependencies on other tasks
Task 5 (runner) ← depends on Task 1 (models), Task 4 (parsers)
Task 6 (metrics) ← depends on Task 1 (models)
Task 7 (reports) ← depends on Task 6 (metrics)
Task 8 (cli) ← depends on all above
Task 9 (integration tests) ← depends on Task 8
Task 10 (verification) ← depends on all above
```

Tasks 1, 3, 4 can be executed in parallel. Tasks 2, 5, 6 can be executed after Task 1. Task 7 after Task 6. Task 8 after 1-7. Tasks 9-10 last.

Recommended serial order: 1 → 2 → 3 → 4 → 5 → 6 → 7 → 8 → 9 → 10.

---

## Summary of All Changed Files

| File | Changes |
|------|---------|
| `src/tokenize_cli/__init__.py` | Docstring update |
| `src/tokenize_cli/models.py` | Rename fields, add weight/JudgeScores/JudgeConfig, update completion_score |
| `src/tokenize_cli/db.py` | Schema: rename column, add judge columns, update CRUD |
| `src/tokenize_cli/suite.py` | Rename YAML key, parse weights, reject negative |
| `src/tokenize_cli/parsers/base.py` | `tool_name` → `methodology_name` |
| `src/tokenize_cli/parsers/claude_code.py` | `tool_name` → `methodology_name` |
| `src/tokenize_cli/parsers/__init__.py` | Registry uses `methodology_name` |
| `src/tokenize_cli/runner.py` | Rename, add JudgeResult/build_judge_prompt/run_judge/get_git_diff, propagate weights |
| `src/tokenize_cli/metrics.py` | Scorecard gains judge fields |
| `src/tokenize_cli/report.py` | Rename, add judge display |
| `src/tokenize_cli/cli.py` | Rename flags, add judge options |
| `tests/conftest.py` | No changes needed (fixtures are generic) |
| `tests/fixtures/sample_suite.yaml` | `tool_commands` → `methodology_commands`, add weight |
| `tests/test_models.py` | Rename, add weight/judge tests |
| `tests/test_db.py` | Rename, add judge roundtrip tests |
| `tests/test_suite.py` | Rename, add weight tests |
| `tests/test_parsers.py` | Rename `tool_name` → `methodology_name` |
| `tests/test_runner.py` | Rename, add judge/weight tests |
| `tests/test_metrics.py` | Rename, add judge scorecard tests |
| `tests/test_report.py` | Rename, add judge display tests |
| `tests/test_cli.py` | Rename flags, add judge CLI tests |
| `tests/test_integration.py` | Rename, add judge/weight integration tests |
