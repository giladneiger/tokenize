# Test Plan: Methodology Rename and Richer Performance Scoring

**Implementation plan:** `docs/plans/2026-03-20-methodology-rename-and-scoring.md`

**Fidelity:** Medium — tests target the planned interfaces, not internal wiring.

**Total tests:** 174 (139 renamed from baseline + 35 new)

---

## Strategy

Two categories of work drive the test plan:

1. **Rename "tool" to "methodology"** — 139 existing tests receive mechanical renames in identifiers, CLI flags, fixture data, and assertion strings. Each retains its original intent; only surface references change. These are listed in Section A for traceability but are not re-enumerated individually.

2. **Weighted validation + LLM-as-judge** — 35 new tests covering the weight field on `ValidationCheck`/`ValidationResult`, the weighted `completion_score` formula, `JudgeScores`/`JudgeConfig` models, `build_judge_prompt`/`run_judge`/`get_git_diff` in the runner, DB roundtrip of judge columns and validation weights, suite YAML weight parsing, metrics judge averages, report judge display, CLI judge options, and integration flows.

Priority order: scenario > integration > boundary > unit.

---

## Section A: Renamed Tests (139 total — mechanical rename only)

Every test below exists today and will be updated with:
- `tool_name=` keyword args become `methodology_name=`
- `tool_commands=` keyword args become `methodology_commands=`
- `--tool` CLI flag becomes `--methodology`
- `--tools` CLI flag becomes `--methodologies`
- `task.tool_commands` assertions become `task.methodology_commands`
- `"tool_name"` JSON key assertions become `"methodology_name"`
- `execute_tool` import/call becomes `execute_methodology`
- `"No tool command"` match strings become `"No methodology command"`
- `"Tool Comparison"` display string becomes `"Methodology Comparison"`
- YAML fixture `tool_commands:` key becomes `methodology_commands:`
- `ClaudeCodeParser.tool_name` becomes `ClaudeCodeParser.methodology_name`
- `ParserRegistry` error messages say "methodology" not "tool"

No new logic is tested; the assertions are identical after substitution.

### test_models.py (15 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R1 | `TestTokenUsage::test_total_tokens` | None (no tool/methodology references) |
| R2 | `TestTokenUsage::test_zero_tokens` | None |
| R3 | `TestTokenUsage::test_cost_calculation_with_pricing` | None |
| R4 | `TestTokenUsage::test_cost_zero_tokens` | None |
| R5 | `TestValidationCheck::test_creation` | None |
| R6 | `TestValidationCheck::test_default_timeout` | None |
| R7 | `TestTaskDefinition::test_creation` | None |
| R8 | `TestTaskDefinition::test_empty_validation_checks` | None |
| R9 | `TestTaskDefinition::test_tool_command` -> `test_methodology_command` | `tool_commands=` -> `methodology_commands=`, assertion key |
| R10 | `TestTaskDefinition::test_tool_commands_default_empty` -> `test_methodology_commands_default_empty` | `task.tool_commands` -> `task.methodology_commands` |
| R11 | `TestSuiteDefinition::test_creation` | None |
| R12 | `TestSuiteDefinition::test_task_ids_must_be_unique` | None |
| R13 | `TestValidationResult::test_passed` | None |
| R14 | `TestValidationResult::test_failed` | None |
| R15 | `TestRunRecord::test_creation` | `tool_name=` -> `methodology_name=` |
| R16 | `TestRunRecord::test_completion_score_partial` | `tool_name=` -> `methodology_name=` |
| R17 | `TestRunRecord::test_completion_score_no_checks` | `tool_name=` -> `methodology_name=` |
| R18 | `TestRunRecord::test_duration_seconds` | `tool_name=` -> `methodology_name=` |
| R19 | `TestRunRecord::test_duration_seconds_default_none` | `tool_name=` -> `methodology_name=` |

### test_db.py (15 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R20 | `TestDatabaseInit::test_creates_db_file` | None |
| R21 | `TestDatabaseInit::test_creates_tables` | None |
| R22 | `TestDatabaseInit::test_idempotent_init` | None |
| R23 | `TestDatabaseInit::test_context_manager_closes_connection` | None |
| R24 | `TestSaveAndLoadRun::test_save_and_load_roundtrip` | `_make_record` helper: `tool_name=` -> `methodology_name=`; assertion `loaded.tool_name` -> `loaded.methodology_name` |
| R25 | `TestSaveAndLoadRun::test_save_assigns_run_id` | `_make_record` helper |
| R26 | `TestSaveAndLoadRun::test_save_assigns_timestamp` | `_make_record` helper |
| R27 | `TestSaveAndLoadRun::test_save_and_load_duration` | `_make_record` helper |
| R28 | `TestSaveAndLoadRun::test_save_and_load_no_duration` | `_make_record` helper |
| R29 | `TestSaveAndLoadRun::test_get_nonexistent_run` | None |
| R30 | `TestQueryRuns::test_list_runs_by_suite` | `_make_record` helper |
| R31 | `TestQueryRuns::test_list_runs_by_tool` -> `test_list_runs_by_methodology` | `tool_name=` -> `methodology_name=` in both `_make_record` and `db.list_runs(methodology_name=...)` |
| R32 | `TestQueryRuns::test_list_runs_by_suite_and_tool` -> `test_list_runs_by_suite_and_methodology` | Same as R31 |
| R33 | `TestQueryRuns::test_list_all_runs` | `_make_record` helper |
| R34 | `TestQueryRuns::test_delete_run` | `_make_record` helper |

### test_suite.py (11 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R35 | `TestLoadSuite::test_load_valid_suite` | None (fixture will be updated) |
| R36 | `TestLoadSuite::test_load_task_details` | None |
| R37 | `TestLoadSuite::test_load_tool_commands` -> `test_load_methodology_commands` | `task.tool_commands` -> `task.methodology_commands` |
| R38 | `TestLoadSuite::test_load_task_without_tool_commands` -> `test_load_task_without_methodology_commands` | `task.tool_commands` -> `task.methodology_commands` |
| R39 | `TestLoadSuite::test_load_nonexistent_file` | None |
| R40 | `TestLoadSuite::test_load_invalid_yaml` | None |
| R41 | `TestValidateSuite::test_validate_valid_suite` | None |
| R42 | `TestValidateSuite::test_validate_missing_description` | None |
| R43 | `TestValidateSuite::test_validate_empty_name` | None |
| R44 | `TestValidateSuite::test_validate_empty_tasks` | None |
| R45 | `TestValidateSuite::test_validate_task_missing_command` | None |

### test_parsers.py (12 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R46 | `TestTokenParserABC::test_cannot_instantiate_base` | None |
| R47 | `TestClaudeCodeParser::test_parse_standard_output` | None |
| R48 | `TestClaudeCodeParser::test_parse_no_commas` | None |
| R49 | `TestClaudeCodeParser::test_parse_with_whitespace_variations` | None |
| R50 | `TestClaudeCodeParser::test_parse_missing_input_tokens` | None |
| R51 | `TestClaudeCodeParser::test_parse_missing_output_tokens` | None |
| R52 | `TestClaudeCodeParser::test_parse_empty_input` | None |
| R53 | `TestClaudeCodeParser::test_tool_name` -> `test_methodology_name` | `ClaudeCodeParser.tool_name` -> `ClaudeCodeParser.methodology_name` |
| R54 | `TestClaudeCodeParser::test_parse_ignores_non_total_token_lines` | None |
| R55 | `TestParserRegistry::test_get_parser_by_name` | None |
| R56 | `TestParserRegistry::test_get_unknown_parser_raises` | Match string update: `"tool"` -> `"methodology"` |
| R57 | `TestParserRegistry::test_list_available` | None |
| R58 | `TestParserRegistry::test_register_custom_parser` | `tool_name = "my-custom-tool"` -> `methodology_name = "my-custom-tool"` |

### test_runner.py (16 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R59 | `TestRunValidationChecks::test_all_checks_pass` | None |
| R60 | `TestRunValidationChecks::test_failing_check` | None |
| R61 | `TestRunValidationChecks::test_mixed_results` | None |
| R62 | `TestRunValidationChecks::test_timeout_handling` | None |
| R63 | `TestRunValidationChecks::test_captures_stdout` | None |
| R64 | `TestRunValidationChecks::test_captures_stderr` | None |
| R65 | `TestRunValidationChecks::test_runs_in_specified_cwd` | None |
| R66 | `TestCountLinesChanged::test_count_lines_in_diff` | None |
| R67 | `TestCountLinesChanged::test_count_zero_changes` | None |
| R68 | `TestExecuteTool::test_execute_returns_output_and_duration` -> `TestExecuteMethodology::...` | `execute_tool` -> `execute_methodology`, `tool_name=` -> `methodology_name=`, `tool_commands=` -> `methodology_commands=` |
| R69 | `TestExecuteTool::test_execute_substitutes_spec_with_shell_quoting` | Same import/kwarg renames |
| R70 | `TestExecuteTool::test_execute_spec_with_shell_metacharacters` | Same |
| R71 | `TestExecuteTool::test_execute_raises_for_missing_tool_command` -> `...missing_methodology_command` | Match string: `"No tool command"` -> `"No methodology command"` |
| R72 | `TestExecuteTool::test_execute_timeout` | Import/kwarg rename |
| R73 | `TestExecuteTool::test_execute_captures_stderr_in_output` | Import/kwarg rename |
| R74 | `TestRecordRun::test_creates_run_record` | `tool_name=` -> `methodology_name=`, `record.tool_name` -> `record.methodology_name` |

### test_metrics.py (16 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R75 | `TestTokensPerLOC::test_basic` | `_make_record` helper: `tool_name=` -> `methodology_name=` |
| R76 | `TestTokensPerLOC::test_zero_loc_returns_infinity` | Same |
| R77 | `TestEfficiencyScore::test_perfect_completion` | Same |
| R78 | `TestEfficiencyScore::test_partial_completion` | Same |
| R79 | `TestEfficiencyScore::test_zero_completion` | Same |
| R80 | `TestEfficiencyScore::test_no_validation_checks_returns_none` | Same |
| R81 | `TestFixLoopOverhead::test_with_review_phase` | Same |
| R82 | `TestFixLoopOverhead::test_no_review_phase` | Same |
| R83 | `TestFixLoopOverhead::test_no_phases` | Same |
| R84 | `TestPlanningToExecutionRatio::test_basic` | Same |
| R85 | `TestPlanningToExecutionRatio::test_no_implementation_phase` | Same |
| R86 | `TestPlanningToExecutionRatio::test_no_planning_phase` | Same |
| R87 | `TestPlanningToExecutionRatio::test_no_phases` | Same |
| R88 | `TestComputeCost::test_basic_pricing` | Same |
| R89 | `TestComputeCost::test_zero_tokens` | Same |
| R90 | `TestScorecard::test_compute_scorecard_single_run` | Same |
| R91 | `TestScorecard::test_compute_scorecard_multiple_runs` | Same |
| R92 | `TestScorecard::test_compute_scorecard_empty_runs` | Same |
| R93 | `TestScorecard::test_scorecard_to_dict` | Same (expected_keys updated in N26) |
| R94 | `TestScorecard::test_scorecard_with_duration` | Same |
| R95 | `TestScorecard::test_scorecard_no_duration` | Same |

### test_report.py (9 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R96 | `TestJsonReport::test_valid_json` | `parsed["tool_name"]` -> `parsed["methodology_name"]` |
| R97 | `TestJsonReport::test_all_fields_present` | Same (expected_keys updated in N30) |
| R98 | `TestJsonReport::test_none_values_serialized_as_null` | None |
| R99 | `TestTableReport::test_contains_tool_name` -> `test_contains_methodology_name` | Assertion checks for methodology name in output |
| R100 | `TestTableReport::test_contains_key_metrics` | None |
| R101 | `TestTableReport::test_handles_none_overhead` | None |
| R102 | `TestComparisonReport::test_compare_two_tools` -> `test_compare_two_methodologies` | None (name values unchanged) |
| R103 | `TestComparisonReport::test_compare_empty_raises` | None |
| R104 | `TestComparisonReport::test_comparison_json_format` | None |

### test_cli.py (30 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R105 | `TestSuiteValidate::test_validate_valid_suite` | None |
| R106 | `TestSuiteValidate::test_validate_nonexistent_suite` | None |
| R107 | `TestSuiteValidate::test_validate_invalid_suite` | None |
| R108 | `TestSuiteShow::test_show_suite` | None |
| R109 | `TestSuiteShow::test_show_suite_json` | None |
| R110 | `TestRunRecord::test_record_run_from_log` | `--tool` -> `--methodology` |
| R111 | `TestRunRecord::test_record_run_manual_tokens` | `--tool` -> `--methodology` |
| R112 | `TestRunRecord::test_record_run_with_validation_results` | `--tool` -> `--methodology` |
| R113 | `TestRunExecute::test_execute_with_echo_tool` -> `test_execute_with_echo_methodology` | `--tool` -> `--methodology`, `tool_commands:` -> `methodology_commands:` in YAML |
| R114 | `TestRunExecuteSuite::test_execute_suite_runs_all_tasks` | `--tool` -> `--methodology`, `tool_commands:` -> `methodology_commands:` in YAML |
| R115 | `TestRunExecuteSuite::test_execute_suite_skips_tasks_without_tool_command` -> `...without_methodology_command` | Same plus skip message assertion |
| R116 | `TestRunList::test_list_runs` | `_seed_runs`: `tool_name=` -> `methodology_name=` |
| R117 | `TestRunList::test_list_runs_filter_by_suite` | Same |
| R118 | `TestRunList::test_list_runs_json` | Same |
| R119 | `TestReport::test_report_for_tool` -> `test_report_for_methodology` | `--tool` -> `--methodology` |
| R120 | `TestReport::test_report_json` | `--tool` -> `--methodology`, `parsed["tool_name"]` -> `parsed["methodology_name"]` |
| R121 | `TestReport::test_report_compare` | `--tools` -> `--methodologies` |
| R122 | `TestRunRecordBoundary::test_record_requires_token_source` | `--tool` -> `--methodology` |
| R123 | `TestRunRecordBoundary::test_record_rejects_partial_tokens` | `--tool` -> `--methodology` |
| R124 | `TestRunRecordBoundary::test_record_rejects_bad_validation_result_format` | `--tool` -> `--methodology` |
| R125 | `TestRunRecordBoundary::test_record_rejects_bad_phase_format` | `--tool` -> `--methodology` |
| R126 | `TestRunRecordBoundary::test_record_rejects_non_numeric_phase_tokens` | `--tool` -> `--methodology` |
| R127 | `TestRunExecuteBoundary::test_execute_rejects_nonexistent_task` | `--tool` -> `--methodology`, `tool_commands:` -> `methodology_commands:` |
| R128 | `TestRunExecuteBoundary::test_execute_rejects_missing_tool_command` -> `...missing_methodology_command` | Same |
| R129 | `TestRunExecuteBoundary::test_execute_handles_parse_error_gracefully` | `--tool` -> `--methodology`, `tool_commands:` -> `methodology_commands:` |
| R130 | `TestRunExecuteBoundary::test_execute_handles_bad_phase_format` | Same |
| R131 | `TestReadOnlyCommandsDbPath::test_run_list_nonexistent_db_dir` | None |
| R132 | `TestReadOnlyCommandsDbPath::test_report_scorecard_nonexistent_db_dir` | `--tool` -> `--methodology` |
| R133 | `TestReadOnlyCommandsDbPath::test_report_compare_nonexistent_db_dir` | `--tools` -> `--methodologies` |
| R134 | `TestParsers::test_list_parsers` | None |

### test_integration.py (5 tests — rename only)

| # | Test Name | Rename Touchpoints |
|---|-----------|-------------------|
| R135 | `TestEndToEndWorkflow::test_full_workflow_manual_recording` | `--tool` -> `--methodology`, `--tools` -> `--methodologies`, `parsed["tool_name"]` -> `parsed["methodology_name"]` |
| R136 | `TestEndToEndWorkflow::test_automated_execute_flow` | `--tool` -> `--methodology`, `tool_commands:` -> `methodology_commands:` in YAML |
| R137 | `TestEndToEndWorkflow::test_log_file_based_recording` | `--tool` -> `--methodology` |
| R138 | `TestEndToEndWorkflow::test_phase_recording` | `--tool` -> `--methodology` |
| R139 | `TestPerformanceSmokeTest::test_report_with_100_runs` | `--tool` -> `--methodology`, `tool_name=` -> `methodology_name=` in `RunRecord` construction |

### Fixture file changes

| File | Change |
|------|--------|
| `tests/fixtures/sample_suite.yaml` | `tool_commands:` -> `methodology_commands:`; first task first check gains `weight: 3.0` |
| `tests/fixtures/invalid_suite.yaml` | No change needed (tests missing top-level fields) |

---

## Section B: New Tests (35 total)

### B.1 — Models: Weight and Judge (6 new tests)

**File:** `tests/test_models.py`

---

#### N1: `TestValidationCheck::test_weight_default`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest, no fixtures |
| **Preconditions** | `ValidationCheck` has `weight: float = 1.0` field |
| **Actions** | `check = ValidationCheck(name="test", command="echo ok")` |
| **Expected outcome** | `check.weight == 1.0` |
| **Interactions** | None |

#### N2: `TestValidationCheck::test_weight_custom`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `check = ValidationCheck(name="test", command="echo ok", weight=3.0)` |
| **Expected outcome** | `check.weight == 3.0` |
| **Interactions** | None |

#### N3: `TestValidationCheck::test_weight_zero`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `check = ValidationCheck(name="test", command="echo ok", weight=0.0)` |
| **Expected outcome** | `check.weight == 0.0` |
| **Interactions** | None |

#### N4: `TestRunRecord::test_completion_score_weighted`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest |
| **Preconditions** | `RunRecord.completion_score` uses weighted formula; `ValidationResult` has `weight` field |
| **Actions** | Create `RunRecord` with two validation results: `weight=3.0, passed=True` and `weight=1.0, passed=False` |
| **Expected outcome** | `record.completion_score == pytest.approx(0.75)` (3.0 / 4.0) |
| **Interactions** | `ValidationResult.weight` -> `RunRecord.completion_score` |

#### N5: `TestRunRecord::test_completion_score_all_zero_weights`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Create `RunRecord` with two results both having `weight=0.0` |
| **Expected outcome** | `record.completion_score is None` |
| **Interactions** | Division-by-zero guard in `completion_score` |

#### N6: `TestRunRecord::test_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest |
| **Preconditions** | `RunRecord` has `judge_scores: Optional[JudgeScores]` field |
| **Actions** | Create `RunRecord` with `judge_scores=JudgeScores(completeness=8.0, correctness=9.0, code_quality=7.5)` |
| **Expected outcome** | `record.judge_scores.completeness == 8.0`, `.correctness == 9.0`, `.code_quality == 7.5` |
| **Interactions** | None |

#### N7: `TestRunRecord::test_judge_scores_default_none`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Create `RunRecord` without `judge_scores` argument |
| **Expected outcome** | `record.judge_scores is None` |
| **Interactions** | None |

---

### B.2 — Database: Judge Roundtrip and Validation Weight (4 new tests)

**File:** `tests/test_db.py`

---

#### N8: `TestSaveAndLoadRun::test_save_and_load_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `db` fixture |
| **Preconditions** | DB schema has `judge_completeness`, `judge_correctness`, `judge_code_quality` columns; `_row_to_record` reconstructs `JudgeScores` |
| **Actions** | Save a `RunRecord` with `judge_scores=JudgeScores(8.0, 9.0, 7.5)`; load it back by `run_id` |
| **Expected outcome** | `loaded.judge_scores.completeness == 8.0`, `.correctness == 9.0`, `.code_quality == 7.5` |
| **Interactions** | `models.JudgeScores` -> `db.save_run` -> `db.get_run` -> `db._row_to_record` |

#### N9: `TestSaveAndLoadRun::test_save_and_load_no_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `db` fixture |
| **Preconditions** | Same |
| **Actions** | Save a `RunRecord` without `judge_scores`; load it back |
| **Expected outcome** | `loaded.judge_scores is None` |
| **Interactions** | Same path; NULL column handling |

#### N10: `TestSaveAndLoadRun::test_save_and_load_validation_weight`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `db` fixture |
| **Preconditions** | `validation_results_json` column includes `weight` in JSON blob; `_row_to_record` reads `weight` with default 1.0 |
| **Actions** | Save a `RunRecord` with `ValidationResult(weight=3.0)`; load it back |
| **Expected outcome** | `loaded.validation_results[0].weight == 3.0` |
| **Interactions** | `models.ValidationResult.weight` -> `db.save_run` JSON serialization -> `db._row_to_record` deserialization |

#### N11: `TestQueryRuns::test_list_runs_by_methodology`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `db` fixture |
| **Preconditions** | `list_runs` accepts `methodology_name` parameter; DB column is `methodology_name` |
| **Actions** | Save records with different `methodology_name` values; call `db.list_runs(methodology_name="claude-code")` |
| **Expected outcome** | Only records with `methodology_name="claude-code"` returned |
| **Interactions** | SQL WHERE clause on renamed column |

*Note: This replaces the renamed R31 and is listed here to confirm the new parameter name works end-to-end. The rename test R31 and this test are the same test post-rename.*

---

### B.3 — Suite: Weight Parsing (3 new tests)

**File:** `tests/test_suite.py`

---

#### N12: `TestLoadSuite::test_load_validation_check_weight`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `sample_suite.yaml` fixture (updated with `weight: 3.0` on first check) |
| **Preconditions** | `load_suite` parses `weight` field from YAML; `ValidationCheck` accepts `weight` |
| **Actions** | Load `sample_suite.yaml`; inspect first task's first check |
| **Expected outcome** | `suite.tasks[0].validation_checks[0].weight == 3.0`; second check `weight == 1.0` (default) |
| **Interactions** | `suite.py` parser -> `models.ValidationCheck` |

#### N13: `TestLoadSuite::test_load_rejects_negative_weight`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest, `tmp_path` |
| **Preconditions** | `load_suite` validates weight >= 0 |
| **Actions** | Write a YAML file with `weight: -1.0` on a validation check; call `load_suite` |
| **Expected outcome** | Raises `SuiteLoadError` with message containing "negative" |
| **Interactions** | `suite.py` weight validation |

#### N14: `TestLoadSuite::test_load_weight_zero_allowed`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest, `tmp_path` |
| **Preconditions** | Same |
| **Actions** | Write a YAML file with `weight: 0.0` on a validation check; call `load_suite` |
| **Expected outcome** | No error; check weight is `0.0` |
| **Interactions** | `suite.py` allows zero weight |

---

### B.4 — Runner: Judge and Weight Propagation (9 new tests)

**File:** `tests/test_runner.py`

---

#### N15: `TestBuildJudgePrompt::test_contains_spec_and_diff`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest |
| **Preconditions** | `build_judge_prompt` function exists in `runner.py` |
| **Actions** | `prompt = build_judge_prompt("Add a login endpoint", "diff --git a/app.py...")` |
| **Expected outcome** | Prompt string contains spec text, diff text, and the three scoring dimensions ("completeness", "correctness", "code_quality") |
| **Interactions** | None |

#### N16: `TestBuildJudgePrompt::test_prompt_is_string`

| Field | Value |
|-------|-------|
| **Type** | Unit |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `prompt = build_judge_prompt("spec", "diff")` |
| **Expected outcome** | `isinstance(prompt, str)` |
| **Interactions** | None |

#### N17: `TestRunJudge::test_successful_judge`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest |
| **Preconditions** | `run_judge` function, `JudgeConfig` model, `JudgeResult` dataclass |
| **Actions** | Create `JudgeConfig(command_template="echo '{\"completeness\": 8, \"correctness\": 9, \"code_quality\": 7}'")`, call `run_judge(config, "spec", "diff")` |
| **Expected outcome** | `result.scores` is not None; `result.warnings == []`; scores match 8.0, 9.0, 7.0 |
| **Interactions** | Shell subprocess -> JSON parse -> score validation -> `JudgeScores` construction |

#### N18: `TestRunJudge::test_judge_invalid_json`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `JudgeConfig(command_template="echo 'not json'")`, call `run_judge` |
| **Expected outcome** | `result.scores is None`; `result.warnings` has 1 entry containing "invalid JSON" |
| **Interactions** | `json.loads` failure path |

#### N19: `TestRunJudge::test_judge_nonzero_exit`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `JudgeConfig(command_template="exit 1")`, call `run_judge` |
| **Expected outcome** | `result.scores is None`; 1 warning about non-zero exit |
| **Interactions** | `subprocess.run` returncode check |

#### N20: `TestRunJudge::test_judge_timeout`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | `JudgeConfig(command_template="sleep 60", timeout_seconds=1)`, call `run_judge` |
| **Expected outcome** | `result.scores is None`; 1 warning containing "timed out" |
| **Interactions** | `subprocess.TimeoutExpired` exception handling |

#### N21: `TestRunJudge::test_judge_missing_fields`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Command returns `{"completeness": 8}` (missing correctness and code_quality); call `run_judge` |
| **Expected outcome** | `result.scores is None`; 1 warning about missing fields |
| **Interactions** | `KeyError` handling in JSON field extraction |

#### N22: `TestRunJudge::test_judge_score_out_of_range`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Command returns `{"completeness": 15, "correctness": 9, "code_quality": 7}`; call `run_judge` |
| **Expected outcome** | `result.scores is None`; 1 warning containing "outside 0-10 range" |
| **Interactions** | Score range validation |

#### N23: `TestGetGitDiff::test_returns_diff_text`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest, `tmp_path` |
| **Preconditions** | `get_git_diff` function in `runner.py` |
| **Actions** | Create a git repo in `tmp_path`; make initial commit; add a line; commit; call `get_git_diff(repo, baseline_sha)` |
| **Expected outcome** | Returned string contains `"+line2"` |
| **Interactions** | `subprocess.run(["git", "diff", ...])` |

#### N24: `TestRunValidationChecksWeight::test_weight_propagated`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest |
| **Preconditions** | `run_validation_checks` propagates `check.weight` to `ValidationResult.weight` |
| **Actions** | Run checks with `weight=3.0` and `weight=1.0`; inspect results |
| **Expected outcome** | `results[0].weight == 3.0`, `results[1].weight == 1.0` |
| **Interactions** | `ValidationCheck.weight` -> `run_validation_checks` -> `ValidationResult.weight` |

#### N25: `TestRunValidationChecksWeight::test_weight_propagated_on_timeout`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same; timeout path also propagates weight |
| **Actions** | Run a check with `command="sleep 60", timeout_seconds=1, weight=5.0` |
| **Expected outcome** | `results[0].weight == 5.0`, `results[0].passed is False` |
| **Interactions** | Timeout exception path still sets weight |

---

### B.5 — Metrics: Judge Score Averages (3 new tests)

**File:** `tests/test_metrics.py`

---

#### N26: `TestScorecard::test_scorecard_with_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest |
| **Preconditions** | `compute_scorecard` computes `avg_judge_completeness/correctness/code_quality`; `Scorecard` has these fields |
| **Actions** | Create two records: `JudgeScores(8.0, 9.0, 7.0)` and `JudgeScores(6.0, 7.0, 8.0)`; compute scorecard |
| **Expected outcome** | `avg_judge_completeness == 7.0`, `avg_judge_correctness == 8.0`, `avg_judge_code_quality == 7.5` |
| **Interactions** | `models.JudgeScores` -> `metrics.compute_scorecard` -> `Scorecard` fields |

#### N27: `TestScorecard::test_scorecard_no_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Create record without `judge_scores`; compute scorecard |
| **Expected outcome** | All three `avg_judge_*` fields are `None` |
| **Interactions** | None-filtering logic |

#### N28: `TestScorecard::test_scorecard_mixed_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest |
| **Preconditions** | Same |
| **Actions** | Create one record with `JudgeScores(8.0, 9.0, 7.0)` and one without; compute scorecard |
| **Expected outcome** | `avg_judge_completeness == 8.0` (averaged over only the record that has scores) |
| **Interactions** | Partial None filtering |

*Also: existing test R93 (`test_scorecard_to_dict`) is updated to expect 15 keys instead of 12 (adds `avg_judge_completeness`, `avg_judge_correctness`, `avg_judge_code_quality`).*

---

### B.6 — Reports: Judge Scores Display (3 new tests)

**File:** `tests/test_report.py`

---

#### N29: `TestJsonReport::test_json_report_includes_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest |
| **Preconditions** | `Scorecard` has judge fields; `format_json_report` calls `scorecard.to_dict()` which includes them |
| **Actions** | Create scorecard with `avg_judge_completeness=8.0, avg_judge_correctness=9.0, avg_judge_code_quality=7.5`; call `format_json_report`; parse JSON |
| **Expected outcome** | `parsed["scorecard"]["avg_judge_completeness"] == 8.0`, etc. |
| **Interactions** | `Scorecard.to_dict()` -> `format_json_report` |

#### N30: `TestTableReport::test_table_report_includes_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Integration |
| **Harness** | pytest |
| **Preconditions** | `format_table_report` adds judge score rows with `/10` format |
| **Actions** | Create scorecard with judge scores; call `format_table_report`; inspect string output |
| **Expected outcome** | Output contains `"/10"` (from the `_fmt_optional_score` formatter) |
| **Interactions** | `_fmt_optional_score` -> `format_table_report` |

#### N31: `TestTableReport::test_judge_scores_na_when_none`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest |
| **Preconditions** | Same; `None` judge scores display as "N/A" |
| **Actions** | Create scorecard with `avg_judge_completeness=None`, etc.; call `format_table_report` |
| **Expected outcome** | Output contains "N/A" in the judge score rows |
| **Interactions** | `_fmt_optional_score(None)` returns "N/A" |

*Also: existing test R97 (`test_all_fields_present`) is updated to expect 15 keys in the scorecard JSON.*

---

### B.7 — CLI: Judge Options (3 new tests)

**File:** `tests/test_cli.py`

---

#### N32: `TestRunRecord::test_record_with_judge_scores`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | `run record` accepts `--judge-completeness`, `--judge-correctness`, `--judge-code-quality` options |
| **Actions** | Invoke `run record` with all three judge flags; read DB to verify |
| **Expected outcome** | `exit_code == 0`; loaded record has `judge_scores.completeness == 8.0`, `.correctness == 9.0`, `.code_quality == 7.5` |
| **Interactions** | CLI option parsing -> `JudgeScores` construction -> `RunRecord` -> `db.save_run` -> `db.get_run` |

#### N33: `TestRunRecord::test_record_partial_judge_scores_rejected`

| Field | Value |
|-------|-------|
| **Type** | Boundary |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | All three judge score flags must be provided together or none |
| **Actions** | Invoke `run record` with only `--judge-completeness 8.0` (missing other two) |
| **Expected outcome** | `exit_code != 0`; error message about providing all three |
| **Interactions** | Partial judge score validation in CLI |

#### N34: `TestRunExecute::test_execute_without_judge_command`

| Field | Value |
|-------|-------|
| **Type** | Scenario |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | `run execute` accepts optional `--judge-command`; omitting it skips judge step |
| **Actions** | Invoke `run execute` without `--judge-command`; load DB record |
| **Expected outcome** | `exit_code == 0`; loaded record has `judge_scores is None` |
| **Interactions** | CLI -> runner (no judge invocation) -> DB (NULL judge columns) |

---

### B.8 — Integration: End-to-End New Features (4 new tests)

**File:** `tests/test_integration.py`

---

#### N35: `TestEndToEndWorkflow::test_manual_judge_score_recording`

| Field | Value |
|-------|-------|
| **Type** | Scenario (end-to-end) |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | Full stack operational: CLI -> DB -> metrics -> report |
| **Actions** | (1) Record a run with `--methodology test-method --judge-completeness 8.0 --judge-correctness 9.0 --judge-code-quality 7.5`; (2) Generate JSON scorecard for `test-method` |
| **Expected outcome** | Scorecard JSON shows `avg_judge_completeness == 8.0`, `avg_judge_correctness == 9.0`, `avg_judge_code_quality == 7.5` |
| **Interactions** | CLI `run record` -> `db.save_run` -> `db.list_runs` -> `compute_scorecard` -> `format_json_report` |

#### N36: `TestEndToEndWorkflow::test_weighted_validation_scoring`

| Field | Value |
|-------|-------|
| **Type** | Scenario (end-to-end) |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | Same |
| **Actions** | Record a run with `--validation-result heavy-test:pass --validation-result light-lint:fail` |
| **Expected outcome** | `exit_code == 0`; run is stored (weight propagation is verified at unit level; this confirms the CLI flow works) |
| **Interactions** | CLI -> `RunRecord` -> `db.save_run` |

#### N37: `TestEndToEndWorkflow::test_methodology_comparison_report`

| Field | Value |
|-------|-------|
| **Type** | Scenario (end-to-end) |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | `report compare --methodologies` flag works; report title says "Methodology Comparison" |
| **Actions** | Record runs for two methodologies with judge scores; invoke `report compare --methodologies method-a,method-b --format json` |
| **Expected outcome** | `exit_code == 0`; JSON output has keys for both methodology names; each has `avg_judge_completeness` |
| **Interactions** | Full pipeline with renamed flag and judge data |

#### N38: `TestEndToEndWorkflow::test_methodology_name_in_run_list_json`

| Field | Value |
|-------|-------|
| **Type** | Scenario (end-to-end) |
| **Harness** | pytest, `cli_runner`, `tmp_path` |
| **Preconditions** | `run list --format json` emits `methodology_name` key, not `tool_name` |
| **Actions** | Record a run; invoke `run list --format json`; parse output |
| **Expected outcome** | Each entry in the JSON array has `"methodology_name"` key with expected value; no `"tool_name"` key present |
| **Interactions** | `run list` JSON serialization uses renamed key |

---

## Summary

| Category | Count |
|----------|-------|
| Renamed tests (Section A) | 139 |
| New model tests (N1-N7) | 7 |
| New DB tests (N8-N11) | 4 |
| New suite tests (N12-N14) | 3 |
| New runner tests (N15-N25) | 11 |
| New metrics tests (N26-N28) | 3 |
| New report tests (N29-N31) | 3 |
| New CLI tests (N32-N34) | 3 |
| New integration tests (N35-N38) | 4 |
| **Total** | **177** |

*Note: The count is 177 rather than the estimated 170-175 because the runner module has more test surface than initially estimated (judge has 6 failure modes plus 2 weight propagation tests plus 2 prompt tests). This is within acceptable range.*

---

## Test-to-Task Mapping

| Impl Task | New Tests | Renamed Tests |
|-----------|-----------|---------------|
| Task 1 (models) | N1-N7 | R1-R19 |
| Task 2 (db) | N8-N11 | R20-R34 |
| Task 3 (suite) | N12-N14 | R35-R45 |
| Task 4 (parsers) | -- | R46-R58 |
| Task 5 (runner) | N15-N25 | R59-R74 |
| Task 6 (metrics) | N26-N28 | R75-R95 |
| Task 7 (reports) | N29-N31 | R96-R104 |
| Task 8 (cli) | N32-N34 | R105-R134 |
| Task 9 (integration) | N35-N38 | R135-R139 |
| Task 10 (verification) | -- | -- |
