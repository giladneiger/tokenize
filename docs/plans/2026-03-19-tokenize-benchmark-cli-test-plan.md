# Tokenize Benchmark CLI — Test Plan

## Strategy Reconciliation

The agreed testing strategy — medium fidelity, pytest, Click CliRunner, file-based fixtures, subprocess-based validation with fake echo commands — aligns with the implementation plan. Specific observations:

- **No paid/external APIs required.** AI coding tools are invoked as subprocesses, and all tests use fake echo-based "tools" that emit parseable token output. No real AI tool invocations are needed.
- **CliRunner is the primary harness.** The plan uses Click throughout, and CliRunner provides in-process CLI testing. This matches the strategy.
- **SQLite is an in-process dependency.** Tests use `tmp_path` for ephemeral databases. No external database setup is needed.
- **Git is required for `count_lines_changed` and `execute` flow tests.** The plan calls `git init` in tmp directories. This is a local-only dependency available on any dev machine.
- **No strategy changes required.** The interaction surface matches expectations: CLI commands, YAML loading, subprocess execution, SQLite storage, metric computation, and report formatting. All are testable with the agreed harness.

---

## Harness Requirements

### Harness 1: Click CliRunner Harness

- **What it does:** Executes CLI commands in-process via Click's `CliRunner`, capturing stdout, stderr, and exit codes.
- **Exposes:** `CliRunner.invoke(main, [...args])` returning a `Result` with `.exit_code`, `.output`, `.exception`.
- **Estimated complexity:** Near zero — provided by Click. Shared via `conftest.py` fixture.
- **Dependencies:** All scenario and integration tests; all CLI-level tests.

### Harness 2: Ephemeral Database Fixture

- **What it does:** Creates a fresh SQLite database in a pytest `tmp_path` for each test, providing clean state isolation.
- **Exposes:** `Database` instance and path. Supports save/load/list/delete operations.
- **Estimated complexity:** Trivial — two fixtures in `conftest.py` (already specified in the implementation plan).
- **Dependencies:** All tests that record or query runs.

### Harness 3: Git Repository Fixture

- **What it does:** Initializes a temporary git repository with an initial commit, providing a baseline SHA for line-counting tests and automated execution tests.
- **Exposes:** A `tmp_path / "repo"` directory with `git init`, configured user, and an initial committed file.
- **Estimated complexity:** Low — ~10 lines of subprocess calls. Reusable as a pytest fixture.
- **Dependencies:** Tests 4, 6, 7, 8, 14, 15, 16.

### Harness 4: Suite YAML Fixture Files

- **What it does:** Provides pre-authored YAML files (valid suite, invalid suite, multi-task suite with fake tool commands) for suite loading and CLI tests.
- **Exposes:** File paths via `conftest.py` fixtures and inline `tmp_path` file creation.
- **Estimated complexity:** Trivial — static YAML files.
- **Dependencies:** All suite-related tests, all execute/execute-suite tests.

---

## Test Plan

### 1. Full manual recording workflow through CLI to comparison report

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB + Suite YAML fixtures
- **Preconditions:** Empty database, valid `sample_suite.yaml` fixture exists.
- **Actions:**
  1. Invoke `suite validate <sample_suite_path>` via CliRunner.
  2. Record 3 runs for tool "claude-code" via `run record` with `--input-tokens`, `--output-tokens`, `--lines-changed`, and `--validation-result tests:pass --validation-result lint:pass`.
  3. Record 2 runs for tool "aider" via `run record` with the same suite/task but different token counts and `--validation-result tests:pass --validation-result lint:fail`.
  4. Invoke `run list --db <path> --format json` and parse the JSON output.
  5. Invoke `report scorecard --db <path> --tool claude-code --input-price 3.0 --output-price 15.0 --format json`.
  6. Invoke `report scorecard --db <path> --tool aider --input-price 3.0 --output-price 15.0 --format json`.
  7. Invoke `report compare --db <path> --tools claude-code,aider --input-price 3.0 --output-price 15.0`.
- **Expected outcome:**
  - Step 1: exit_code == 0, output contains "valid" or "ok" (source: implementation plan Task 9, `suite_validate` command).
  - Step 4: JSON array has exactly 5 entries (source: 3 + 2 recordings).
  - Step 5: JSON `scorecard.total_runs` == 3, `avg_completion_score` == 1.0, `full_pass_rate` == 1.0 (source: all validation results passed, per metrics formula in Task 6).
  - Step 6: JSON `scorecard.avg_completion_score` == 0.5, `full_pass_rate` == 0.0 (source: 1/2 checks pass per run, no run has all checks passing).
  - Step 7: exit_code == 0, output contains both "claude-code" and "aider" (source: `format_comparison_report` in Task 8).
- **Interactions:** CLI -> suite loader, CLI -> DB (save_run, list_runs), CLI -> metrics engine (compute_scorecard), CLI -> report generator.

### 2. Automated single-task execution through CLI to scorecard

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB + Git Repository fixture + inline suite YAML
- **Preconditions:** Initialized git repo with an initial commit. Suite YAML with one task that has a `tool_commands` entry for "fake-tool" (an echo command emitting token counts). A validation check using `true`.
- **Actions:**
  1. Invoke `run execute --db <path> --suite-file <suite> --task task-1 --tool fake-tool --repo <repo> --parser claude-code`.
  2. Invoke `report scorecard --db <path> --tool fake-tool --input-price 3.0 --output-price 15.0 --format json`.
- **Expected outcome:**
  - Step 1: exit_code == 0, output contains "recorded" or "saved" (source: Task 9 `run_execute` implementation).
  - Step 2: JSON `scorecard.total_runs` == 1, `avg_total_tokens` matches the sum of input + output tokens from the echo command, `avg_completion_score` == 1.0 (source: the `true` validation check passes).
- **Interactions:** CLI -> suite loader -> runner (execute_tool with subprocess) -> parser (ClaudeCodeParser) -> runner (run_validation_checks) -> runner (count_lines_changed via git) -> DB (save_run) -> metrics -> report.

### 3. Automated suite-level execution runs all eligible tasks

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB + Git Repository fixture + inline suite YAML
- **Preconditions:** Initialized git repo. Suite YAML with 2 tasks, both having `tool_commands` for "fake-tool" with different token counts.
- **Actions:**
  1. Invoke `run execute-suite --db <path> --suite-file <suite> --tool fake-tool --repo <repo> --parser claude-code`.
  2. Invoke `run list --db <path> --format json`.
- **Expected outcome:**
  - Step 1: exit_code == 0 (source: Task 9 `run_execute_suite`).
  - Step 2: JSON array has exactly 2 entries, with distinct `task_id` values matching the suite's task IDs (source: execute-suite iterates all tasks per Decision 14).
- **Interactions:** CLI -> suite loader -> runner (execute_tool x2) -> parser x2 -> validation x2 -> line counting x2 -> DB.

### 4. Suite execution skips tasks without tool command and continues

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB + Git Repository fixture + inline suite YAML
- **Preconditions:** Suite with 2 tasks: one has `tool_commands` for "fake-tool", the other only has `tool_commands` for "other-tool".
- **Actions:**
  1. Invoke `run execute-suite --db <path> --suite-file <suite> --tool fake-tool --repo <repo> --parser claude-code`.
  2. Invoke `run list --db <path> --format json`.
- **Expected outcome:**
  - Step 1: exit_code == 0, output contains "skip" (case-insensitive) for the unsupported task (source: Decision 14 — tasks without a tool_commands entry are skipped with a warning).
  - Step 2: JSON array has exactly 1 entry, for the supported task only.
- **Interactions:** CLI -> suite loader -> runner (conditional skip logic) -> DB.

### 5. Log-file-based recording extracts tokens and produces correct scorecard

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB
- **Preconditions:** A log file containing Claude Code-format token output lines. Empty database.
- **Actions:**
  1. Create a log file: `"Session output...\nTotal input tokens: 95,000\nTotal output tokens: 42,000\n"`.
  2. Invoke `run record --db <path> --suite test-suite --task task-1 --tool claude-code --log-file <log> --lines-changed 77`.
  3. Invoke `report scorecard --db <path> --tool claude-code --input-price 3.0 --output-price 15.0 --format json`.
- **Expected outcome:**
  - Step 2: exit_code == 0 (source: Task 9 `run_record` with `--log-file` path).
  - Step 3: JSON `scorecard.avg_total_tokens` == 137000 (95000 + 42000), `avg_completion_score` is null (no validation results provided) (source: metric formulas in Task 6, Decision 13).
- **Interactions:** CLI -> parser (ClaudeCodeParser) -> DB -> metrics -> report.

### 6. Phase data recording and retrieval through metrics

- **Type:** scenario
- **Harness:** CliRunner + Ephemeral DB
- **Preconditions:** Empty database.
- **Actions:**
  1. Invoke `run record --db <path> --suite test-suite --task task-1 --tool generic-tool --input-tokens 100000 --output-tokens 50000 --lines-changed 60 --phase planning:30000:10000 --phase implementation:70000:40000`.
  2. Query the database directly to verify phases are stored.
- **Expected outcome:**
  - Step 1: exit_code == 0.
  - Step 2: The loaded `RunRecord` has `phases["planning"].input_tokens == 30000` and `phases["implementation"].input_tokens == 70000` (source: Task 9 phase parsing, Task 4 DB roundtrip).
- **Interactions:** CLI (phase parsing) -> DB (save with phases_json) -> DB (load with deserialized phases).

### 7. Suite validate and show commands display correct information

- **Type:** integration
- **Harness:** CliRunner + Suite YAML fixtures
- **Preconditions:** `sample_suite.yaml` with 2 tasks, tool_commands, and validation checks.
- **Actions:**
  1. Invoke `suite validate <sample_suite_path>`.
  2. Invoke `suite show <sample_suite_path>`.
  3. Invoke `suite show <sample_suite_path> --format json`.
- **Expected outcome:**
  - Step 1: exit_code == 0, output mentions "valid" (source: Task 9).
  - Step 2: exit_code == 0, output contains "python-backend-suite" and "add-health-endpoint" (source: Task 9 `suite_show` text format).
  - Step 3: exit_code == 0, JSON parses successfully, `name` == "python-backend-suite" (source: Task 9 `suite_show` JSON format).
- **Interactions:** CLI -> suite loader -> suite validator.

### 8. Database save/load roundtrip preserves all RunRecord fields

- **Type:** integration
- **Harness:** Ephemeral DB
- **Preconditions:** Fresh database in tmp_path.
- **Actions:**
  1. Create a `RunRecord` with: specific suite_name, task_id, tool_name, token_usage (10000 input, 5000 output), lines_changed=50, 2 validation_results (one pass, one fail), phases with "planning" and "implementation", duration_seconds=42.5.
  2. Save via `db.save_run(record)`.
  3. Load via `db.get_run(run_id)`.
- **Expected outcome:**
  - All fields match the original: suite_name, task_id, tool_name, token_usage.input_tokens, token_usage.output_tokens, lines_changed, len(validation_results)==2, validation_results[0].passed==True, validation_results[1].passed==False, phases["planning"].input_tokens==4000, duration_seconds==42.5, run_id is not None, timestamp is not None (source: Task 4 DB layer specification).
- **Interactions:** DB (save_run serializing JSON) <-> DB (get_run deserializing JSON).

### 9. Database query filters work correctly (suite, tool, combined)

- **Type:** integration
- **Harness:** Ephemeral DB
- **Preconditions:** Database seeded with runs: 2 for suite-a/claude-code, 1 for suite-a/aider, 1 for suite-b/claude-code.
- **Actions:**
  1. `db.list_runs(suite_name="suite-a")` — expect 3 runs.
  2. `db.list_runs(tool_name="claude-code")` — expect 3 runs.
  3. `db.list_runs(suite_name="suite-a", tool_name="claude-code")` — expect 2 runs.
  4. `db.list_runs()` — expect 4 runs.
  5. `db.delete_run(run_id)` then `db.get_run(run_id)` — expect None.
- **Expected outcome:** Counts match as specified above (source: Task 4 `list_runs` implementation with WHERE clause building).
- **Interactions:** DB layer only — tests the query builder logic.

### 10. Suite loader correctly parses YAML with all fields including tool_commands

- **Type:** integration
- **Harness:** Suite YAML fixtures
- **Preconditions:** `sample_suite.yaml` exists with 2 tasks, validation checks, and tool_commands.
- **Actions:**
  1. Call `load_suite(sample_suite_path)`.
  2. Inspect the returned `SuiteDefinition`.
- **Expected outcome:**
  - `suite.name == "python-backend-suite"`, `len(suite.tasks) == 2` (source: fixture file in Task 5).
  - First task: `id == "add-health-endpoint"`, `len(validation_checks) == 2`, `validation_checks[0].timeout_seconds == 60`, `validation_checks[1].timeout_seconds == 300` (default), `"claude-code" in tool_commands`, `"aider" in tool_commands` (source: fixture YAML structure).
- **Interactions:** suite.py -> PyYAML -> models.py (SuiteDefinition, TaskDefinition, ValidationCheck construction).

### 11. Parser registry returns correct parsers and rejects unknown tools

- **Type:** integration
- **Harness:** Direct Python calls
- **Preconditions:** Default parser registry with built-in ClaudeCodeParser registered.
- **Actions:**
  1. `ParserRegistry.get("claude-code")` — returns ClaudeCodeParser instance.
  2. `ParserRegistry.get("no-such-tool")` — raises KeyError.
  3. `ParserRegistry.list_available()` — returns list containing "claude-code".
  4. Register a custom parser, retrieve it, then clean up.
- **Expected outcome:**
  - Step 1: isinstance check passes (source: Task 3 registry auto-registration).
  - Step 2: KeyError raised with message containing "no-such-tool" (source: Task 3 `get` method).
  - Step 3: list contains "claude-code" (source: Task 3).
  - Step 4: custom parser retrievable after registration (source: Task 3 `register` method).
- **Interactions:** parsers/__init__.py registry <-> parser classes.

### 12. ClaudeCodeParser extracts tokens from realistic output

- **Type:** integration
- **Harness:** Fixture file (`claude_code_output.txt`)
- **Preconditions:** Fixture file with lines: `Total input tokens:    150,000` and `Total output tokens:   45,000`.
- **Actions:**
  1. Read fixture, parse with `ClaudeCodeParser().parse(text)`.
  2. Parse text with no commas: `"Total input tokens: 5000\nTotal output tokens: 2000\n"`.
  3. Parse text with extra whitespace.
  4. Parse text missing input tokens line.
  5. Parse text missing output tokens line.
  6. Parse empty string.
- **Expected outcome:**
  - Step 1: input_tokens==150000, output_tokens==45000 (source: Task 3 fixture).
  - Step 2: input_tokens==5000, output_tokens==2000 (source: regex handles non-comma numbers).
  - Step 3: Still parses correctly (source: `\s+` in regex).
  - Steps 4-6: All raise ValueError (source: Task 3 parser error handling).
- **Interactions:** ClaudeCodeParser -> regex matching -> TokenUsage construction.

### 13. Metrics formulas produce correct values for known inputs

- **Type:** invariant
- **Harness:** Direct Python calls
- **Preconditions:** Constructed `RunRecord` objects with known field values.
- **Actions and expected outcomes (each sub-test is an assertion):**
  1. `compute_tokens_per_loc(record with 15000 total tokens, 30 LOC)` == 500.0 (source: formula `total_tokens / lines_changed` in Task 6).
  2. `compute_tokens_per_loc(record with 0 LOC)` == float("inf") (source: Task 6 zero-LOC handling).
  3. `compute_efficiency_score(record with completion_score=1.0, total_tokens=150000)` == approx(1.0/150000*1000000) (source: formula in Task 6).
  4. `compute_efficiency_score(record with no validation checks)` is None (source: Decision 13, Task 6).
  5. `compute_efficiency_score(record with completion_score=0.0)` == 0.0 (source: Task 6).
  6. `compute_fix_loop_overhead(record with review phase 45000 tokens, total 150000)` == approx(0.3) (source: formula in Task 6).
  7. `compute_fix_loop_overhead(record with phases but no review)` == 0.0 (source: Task 6).
  8. `compute_fix_loop_overhead(record with empty phases)` is None (source: Task 6).
  9. `compute_planning_to_execution_ratio(record with planning=40000, implementation=80000)` == approx(0.5) (source: formula in Task 6).
  10. `compute_planning_to_execution_ratio(record with no implementation phase)` is None (source: Task 6).
  11. `compute_cost(record with 1M input, 500K output, $3/$15 pricing)` == approx(10.5) (source: formula in Task 6).
- **Interactions:** metrics.py pure functions only — no I/O.

### 14. Scorecard aggregation computes correct averages across multiple runs

- **Type:** invariant
- **Harness:** Direct Python calls
- **Preconditions:** List of 2+ `RunRecord` objects with known values.
- **Actions:**
  1. `compute_scorecard([r1, r2], ...)` where r1 has 150K total tokens and r2 has 300K.
  2. `compute_scorecard([], ...)` — empty list.
  3. `compute_scorecard([r1_with_duration_30, r2_with_duration_50], ...)`.
  4. `compute_scorecard([r_no_duration], ...)`.
- **Expected outcome:**
  - Step 1: `avg_total_tokens == 225000`, `total_runs == 2` (source: Task 6 `_safe_avg`).
  - Step 2: `total_runs == 0`, `avg_total_tokens == 0.0` (source: Task 6 empty scorecard).
  - Step 3: `avg_duration_seconds == approx(40.0)` (source: Task 6).
  - Step 4: `avg_duration_seconds is None` (source: Task 6 `_safe_avg_optional` with all None).
- **Interactions:** metrics.py (compute_scorecard calls individual metric functions).

### 15. Validation check execution captures pass/fail/timeout correctly

- **Type:** integration
- **Harness:** Direct Python calls (subprocess-based)
- **Preconditions:** None (uses system shell commands).
- **Actions:**
  1. `run_validation_checks([check("echo ok"), check("echo ok")])` — 2 passing checks.
  2. `run_validation_checks([check("exit 1")])` — failing check.
  3. `run_validation_checks([check("echo ok"), check("exit 1")])` — mixed.
  4. `run_validation_checks([check("sleep 60", timeout=1)])` — timeout.
  5. `run_validation_checks([check("echo hello")])` — verify stdout captured.
  6. `run_validation_checks([check("echo error >&2 && exit 1")])` — verify stderr captured.
- **Expected outcome:**
  - Step 1: 2 results, all passed==True, exit_code==0 (source: Task 7).
  - Step 2: 1 result, passed==False, exit_code==1 (source: Task 7).
  - Step 3: results[0].passed==True, results[1].passed==False (source: Task 7).
  - Step 4: 1 result, passed==False (source: Task 7 timeout handling).
  - Step 5: "hello" in stdout (source: Task 7).
  - Step 6: "error" in stderr (source: Task 7).
- **Interactions:** runner.py -> subprocess (shell execution) -> ValidationResult construction.

### 16. Tool execution substitutes spec safely and captures output with timing

- **Type:** integration
- **Harness:** Direct Python calls + tmp_path
- **Preconditions:** TaskDefinition with tool_commands entries.
- **Actions:**
  1. Execute with `tool_commands={"echo-tool": "echo 'hello from tool'"}` — verify output contains "hello from tool" and duration_seconds >= 0.
  2. Execute with `spec="implement feature X"`, `tool_commands={"echo-tool": "echo {spec}"}` — verify "implement feature X" in output.
  3. Execute with `spec="it's a $(dangerous) \`spec\` with $VAR"`, `tool_commands={"echo-tool": "echo {spec}"}` — verify literal metacharacters appear in output (not interpreted).
  4. Execute with `tool_commands={}` for a missing tool — verify ValueError raised.
  5. Execute with `tool_commands={"slow-tool": "sleep 60"}`, timeout=1 — verify TimeoutError raised.
  6. Execute with command that writes to stderr — verify stderr included in output.
- **Expected outcome:**
  - Step 1: ExecutionResult with output containing "hello from tool", duration >= 0 (source: Task 7).
  - Step 2: output contains "implement feature X" (source: Task 7, Decision 12 shlex.quote).
  - Step 3: output contains literal "$(dangerous)" and "$VAR" (source: Decision 12 — shlex.quote prevents shell interpretation).
  - Step 4: ValueError with "No tool command" (source: Task 7).
  - Step 5: TimeoutError raised (source: Task 7).
  - Step 6: stderr content in output (source: Task 7 stdout+stderr concatenation).
- **Interactions:** runner.py -> shlex.quote -> subprocess (shell=True) -> ExecutionResult.

### 17. Git line counting produces correct diff statistics

- **Type:** integration
- **Harness:** Git Repository fixture
- **Preconditions:** Git repo with initial commit.
- **Actions:**
  1. Add 2 new lines to a file, commit, call `count_lines_changed(repo, baseline_sha)` — expect 2.
  2. No changes since baseline — expect 0.
- **Expected outcome:**
  - Step 1: returns 2 (source: Task 7 `count_lines_changed` via `git diff --numstat`).
  - Step 2: returns 0 (source: Task 7).
- **Interactions:** runner.py -> git subprocess.

### 18. Report JSON format contains all required scorecard fields

- **Type:** integration
- **Harness:** Direct Python calls
- **Preconditions:** Constructed `Scorecard` object.
- **Actions:**
  1. `format_json_report("claude-code", scorecard)` — parse as JSON.
  2. Verify all expected keys present in `scorecard` sub-object.
  3. Test with None values (e.g., `avg_fix_loop_overhead=None`) — verify serialized as JSON null.
- **Expected outcome:**
  - Step 1: Valid JSON, `tool_name == "claude-code"`, `scorecard.total_runs` matches (source: Task 8).
  - Step 2: Keys include: total_runs, avg_total_tokens, avg_input_tokens, avg_output_tokens, avg_completion_score, avg_tokens_per_loc, avg_efficiency_score, avg_cost, avg_fix_loop_overhead, avg_planning_to_execution_ratio, full_pass_rate, avg_duration_seconds (source: Task 8, Scorecard.to_dict).
  - Step 3: None values are JSON null (source: json.dumps default behavior).
- **Interactions:** report.py -> Scorecard.to_dict -> json.dumps.

### 19. Report table format contains human-readable metric values

- **Type:** integration
- **Harness:** Direct Python calls
- **Preconditions:** Constructed Scorecard with known values.
- **Actions:**
  1. `format_table_report("claude-code", scorecard)` — inspect string output.
- **Expected outcome:**
  - Contains "claude-code" (source: Task 8 table title).
  - Contains formatted token count (e.g., "150,000") (source: Task 8 `f"{:,.0f}"`).
  - Contains completion score as percentage (e.g., "85" for 0.85) (source: Task 8 `_fmt_optional_pct`).
  - Contains cost value (e.g., "1.05") (source: Task 8).
  - None overhead displays as "N/A" (source: Task 8 `_fmt_optional_pct`).
- **Interactions:** report.py -> rich Console/Table -> string export.

### 20. Comparison report shows all tools side by side

- **Type:** integration
- **Harness:** Direct Python calls
- **Preconditions:** Two Scorecard objects with different values.
- **Actions:**
  1. `format_comparison_report({"claude-code": sc_a, "aider": sc_b})` — table format.
  2. `format_comparison_report({"tool-a": sc_a, "tool-b": sc_b}, output_format="json")` — JSON format.
  3. `format_comparison_report({})` — empty dict.
- **Expected outcome:**
  - Step 1: output contains both "claude-code" and "aider" (source: Task 8).
  - Step 2: Valid JSON with "tool-a" and "tool-b" as keys (source: Task 8).
  - Step 3: Raises ValueError with "at least" (source: Task 8).
- **Interactions:** report.py -> rich Table (multi-column) or json.dumps.

### 21. CLI run list displays runs with correct filtering

- **Type:** integration
- **Harness:** CliRunner + Ephemeral DB
- **Preconditions:** Database seeded with 3 runs for suite-a and 1 run for suite-b.
- **Actions:**
  1. `run list --db <path>` — expect all 4 runs in output.
  2. `run list --db <path> --suite suite-a` — expect only suite-a runs, "task-other" absent.
  3. `run list --db <path> --format json` — expect valid JSON array with 4 entries.
- **Expected outcome:**
  - Step 1: exit_code == 0, all task IDs present in output (source: Task 9).
  - Step 2: exit_code == 0, "task-other" not in output (source: Task 9 filter).
  - Step 3: exit_code == 0, parseable JSON (source: Task 9 JSON format).
- **Interactions:** CLI -> DB (list_runs with filters) -> text/JSON formatting.

### 22. CLI parsers list shows registered parsers

- **Type:** integration
- **Harness:** CliRunner
- **Preconditions:** Default parser registry.
- **Actions:**
  1. Invoke `parsers list`.
- **Expected outcome:**
  - exit_code == 0, output contains "claude-code" (source: Task 9, Task 3 auto-registration).
- **Interactions:** CLI -> ParserRegistry.list_available.

### 23. Suite loader rejects invalid YAML structures

- **Type:** boundary
- **Harness:** Direct Python calls + tmp_path
- **Preconditions:** Various malformed YAML files.
- **Actions:**
  1. `load_suite(Path("/nonexistent.yaml"))` — raises SuiteLoadError matching "not found".
  2. `load_suite(tmp_path / "bad.yaml")` with content `": : : invalid yaml ["` — raises SuiteLoadError matching "parse" (case-insensitive).
  3. `load_suite(tmp_path / "missing.yaml")` with content `"name: bad\nrepo_url: x\ntasks: 'not a list'"` — raises SuiteLoadError (missing description or tasks not list).
- **Expected outcome:** All raise `SuiteLoadError` with descriptive messages (source: Task 5 error handling).
- **Interactions:** suite.py error paths.

### 24. Suite validator catches semantic errors

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** Constructed `SuiteDefinition` objects with specific defects.
- **Actions:**
  1. `validate_suite(suite_with_empty_name)` — errors list contains "name".
  2. `validate_suite(suite_with_empty_tasks_list)` — errors list contains "task".
  3. `validate_suite(suite_with_empty_check_command)` — errors list contains "command".
  4. `validate_suite(valid_suite)` — returns empty list.
- **Expected outcome:** Error messages are descriptive and match expected patterns (source: Task 5 `validate_suite`).
- **Interactions:** suite.py validation logic only.

### 25. CLI run record rejects invalid input combinations

- **Type:** boundary
- **Harness:** CliRunner
- **Preconditions:** Empty database.
- **Actions:**
  1. Invoke `run record` with neither `--log-file` nor `--input-tokens`/`--output-tokens` — expect non-zero exit.
  2. Invoke `run record` with only `--input-tokens` but not `--output-tokens` — expect non-zero exit.
  3. Invoke `run record` with `--validation-result "bad-format"` (no colon) — expect non-zero exit.
  4. Invoke `run record` with `--phase "bad-format"` (not name:input:output) — expect non-zero exit.
- **Expected outcome:** All exit with non-zero code and descriptive error messages (source: Task 9 `run_record` validation logic).
- **Interactions:** CLI argument validation.

### 26. CLI run execute rejects missing task ID and missing tool

- **Type:** boundary
- **Harness:** CliRunner + inline suite YAML + Git Repository fixture
- **Preconditions:** Suite YAML exists, git repo exists.
- **Actions:**
  1. Invoke `run execute` with `--task nonexistent-task` — expect non-zero exit with message about task not found.
  2. Invoke `run execute` with a task that has no `tool_commands` for the specified tool — expect non-zero exit.
- **Expected outcome:** Descriptive error messages (source: Task 9 execute command error handling).
- **Interactions:** CLI -> suite loader -> error path.

### 27. SuiteDefinition rejects duplicate task IDs

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. Construct `SuiteDefinition` with two tasks having the same `id`.
- **Expected outcome:** Raises `ValueError` matching "Duplicate task IDs" (source: Task 2 `SuiteDefinition.__post_init__`).
- **Interactions:** models.py validation.

### 28. TokenUsage cost calculation is accurate at scale

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. `TokenUsage(1_000_000, 500_000).cost(3.0, 15.0)` == approx(10.5).
  2. `TokenUsage(0, 0).cost(3.0, 15.0)` == 0.0.
  3. `TokenUsage(1, 1).cost(3.0, 15.0)` — verify small but non-zero result.
- **Expected outcome:** Step 1: 10.5 (source: formula `input * price/1M + output * price/1M` from Task 2). Step 2: 0.0. Step 3: positive float close to zero.
- **Interactions:** models.py only.

### 29. RunRecord completion_score handles all cases correctly

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. `RunRecord` with 3 validation results (2 pass, 1 fail) — completion_score == approx(2/3).
  2. `RunRecord` with empty validation_results — completion_score is None (source: Decision 13).
  3. `RunRecord` with all passing — completion_score == 1.0.
  4. `RunRecord` with all failing — completion_score == 0.0.
- **Expected outcome:** As stated (source: Task 2 `completion_score` property, Decision 13).
- **Interactions:** models.py only.

### 30. Database handles concurrent initialization idempotently

- **Type:** boundary
- **Harness:** Ephemeral DB
- **Preconditions:** None.
- **Actions:**
  1. `Database(path)` — creates file.
  2. `Database(path)` again on same path — does not raise.
  3. Verify `list_tables()` contains "runs".
- **Expected outcome:** No errors on second initialization (source: Task 4 `CREATE TABLE IF NOT EXISTS`).
- **Interactions:** DB layer -> SQLite.

### 31. Database get_run returns None for nonexistent ID

- **Type:** boundary
- **Harness:** Ephemeral DB
- **Preconditions:** Empty database.
- **Actions:**
  1. `db.get_run("nonexistent-id")`.
- **Expected outcome:** Returns None (source: Task 4).
- **Interactions:** DB layer.

### 32. ClaudeCodeParser rejects partial/ambiguous output

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. Parse text with only "Total output tokens" (no input) — raises ValueError matching "input".
  2. Parse text with only "Total input tokens" (no output) — raises ValueError matching "output".
  3. Parse empty string — raises ValueError.
  4. Parse text with non-"Total" token lines (e.g., "Some random tokens: 999") plus valid Total lines — returns only the Total values.
- **Expected outcome:** Steps 1-3: ValueError raised. Step 4: input_tokens==150000, output_tokens==45000 (ignoring the random line) (source: Task 3 regex uses "Total input tokens:" prefix).
- **Interactions:** parsers/claude_code.py regex matching.

### 33. RunRecord duration_seconds defaults to None

- **Type:** boundary
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. Create RunRecord without `duration_seconds` — verify it is None.
  2. Create RunRecord with `duration_seconds=45.2` — verify it is 45.2.
- **Expected outcome:** As stated (source: Task 2 model definition, `Optional[float] = None`).
- **Interactions:** models.py only.

### 34. Report generation completes within 5 seconds for 100 runs

- **Type:** invariant (performance)
- **Harness:** CliRunner + Ephemeral DB
- **Preconditions:** Database seeded with 100 RunRecord entries.
- **Actions:**
  1. Time the execution of `report scorecard --format json` via CliRunner.
- **Expected outcome:** Elapsed time < 5.0 seconds (source: Task 10 performance smoke test). This is a generous threshold — any violation indicates a severe performance bug (e.g., O(n^2) query, unbounded serialization).
- **Interactions:** CLI -> DB (load 100 records) -> metrics (compute 100 scorecards) -> report (JSON format).

### 35. TokenParser ABC cannot be instantiated directly

- **Type:** unit
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. `TokenParser()` — raises TypeError.
- **Expected outcome:** TypeError raised because parse() is abstract (source: Task 3 ABC definition).
- **Interactions:** parsers/base.py only.

### 36. ClaudeCodeParser.tool_name is "claude-code"

- **Type:** unit
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. Check `ClaudeCodeParser.tool_name`.
- **Expected outcome:** == "claude-code" (source: Task 3).
- **Interactions:** parsers/claude_code.py class attribute.

### 37. Scorecard.to_dict produces complete dictionary

- **Type:** unit
- **Harness:** Direct Python calls
- **Preconditions:** Constructed Scorecard with known values.
- **Actions:**
  1. `scorecard.to_dict()` — verify it returns a dict with all 12 expected keys.
- **Expected outcome:** Dict contains: total_runs, avg_total_tokens, avg_input_tokens, avg_output_tokens, avg_completion_score, avg_tokens_per_loc, avg_efficiency_score, avg_cost, avg_fix_loop_overhead, avg_planning_to_execution_ratio, full_pass_rate, avg_duration_seconds (source: Task 6 Scorecard.to_dict).
- **Interactions:** metrics.py only.

### 38. record_run assembles a correct RunRecord

- **Type:** unit
- **Harness:** Direct Python calls
- **Preconditions:** None.
- **Actions:**
  1. Call `record_run(suite_name="my-suite", task_id="task-1", tool_name="claude-code", token_usage=TokenUsage(5000, 3000), lines_changed=25, validation_results=[one_pass], phases={"planning": TokenUsage(2000, 1000)})`.
- **Expected outcome:** Returns RunRecord with matching fields, completion_score==1.0 (source: Task 7 `record_run` function).
- **Interactions:** runner.py -> models.py.

---

## Coverage Summary

### Covered

| Area | Tests | Coverage |
|------|-------|----------|
| **Full user workflows** (manual recording, automated execution, suite execution, report comparison) | Tests 1-6 | All primary user paths exercised end-to-end |
| **CLI commands** (suite validate/show, run execute/execute-suite/record/list, report scorecard/compare, parsers list) | Tests 1-7, 21-22 | Every CLI subcommand appears in at least one test |
| **Database operations** (create, save, load, list with filters, delete) | Tests 8-9, 30-31 | Full CRUD coverage |
| **Suite loading** (valid YAML, invalid YAML, missing fields, tool_commands) | Tests 10, 23-24 | Happy path and error paths |
| **Parser system** (registry, ClaudeCodeParser, ABC, error cases) | Tests 11-12, 32, 35-36 | All parser behaviors including edge cases |
| **Metrics engine** (all 6 formulas, scorecard aggregation, edge cases) | Tests 13-14 | Every formula pinned with known inputs |
| **Runner** (tool execution, validation, line counting, spec quoting) | Tests 15-17 | All runner functions including security (shlex.quote) |
| **Report generation** (JSON, table, comparison, error cases) | Tests 18-20 | All three report formats |
| **Data models** (TokenUsage, RunRecord, SuiteDefinition, ValidationCheck) | Tests 27-29, 33, 37-38 | Key model behaviors and invariants |
| **Performance** | Test 34 | Smoke test ensuring report generation stays under 5s for 100 runs |

### Explicitly Excluded (per agreed strategy)

| Area | Reason | Risk |
|------|--------|------|
| **Real AI tool invocation** (calling actual Claude Code, Aider, etc.) | No paid API access needed; subprocess behavior tested with echo commands | Low — subprocess invocation is a thin wrapper. The only untested path is tool-specific output format changes, which are mitigated by the parser test fixtures based on real output samples. |
| **Visual/rendering accuracy of rich tables** | Medium-fidelity strategy — we assert content presence, not pixel-perfect layout | Low — rich is a mature library; layout bugs would be cosmetic, not functional. |
| **Concurrent database access** | SQLite handles concurrent reads natively; concurrent writes are unlikely in CLI usage | Low — single-user CLI tool. |
| **Cross-platform behavior** (Windows path handling, shell differences) | Development targets macOS/Linux per project context | Medium — Windows users would need separate validation. Noted as a future concern if distribution broadens. |
