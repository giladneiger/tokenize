# tokenize-bench

Benchmark and compare token efficiency across AI coding tools and methodologies.

There's no standard way to measure whether a tool like Claude Code, Aider, Copilot, or a methodology like trycycle, ralph-loop, or bmad is actually cost-efficient. **tokenize-bench** fills that gap: define benchmark tasks, run them through different tools, and get a scorecard comparing cost, performance, and efficiency.

## Install

```bash
pip install -e .
```

Requires Python 3.11+.

## Quick Start

### 1. Define a benchmark suite

Create a YAML file describing your tasks and how each tool should be invoked:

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
    tool_commands:
      claude-code: "claude -p {spec} --output-format text"
      aider: "aider --message {spec}"
```

Validate it:

```bash
tokenize-bench suite validate my_suite.yaml
```

### 2. Run a benchmark (automated)

Execute a single task with a specific tool:

```bash
tokenize-bench run execute \
  --suite-file my_suite.yaml \
  --task add-health-endpoint \
  --tool claude-code \
  --repo /path/to/target-repo
```

Or run all tasks in a suite for a given tool:

```bash
tokenize-bench run execute-suite \
  --suite-file my_suite.yaml \
  --tool claude-code \
  --repo /path/to/target-repo
```

The tool is invoked as a subprocess, token usage is parsed from its output, validation checks are run, and everything is recorded automatically.

### 3. Record a run manually

If you already have results (e.g., from a log file):

```bash
tokenize-bench run record \
  --suite-name my-suite \
  --task-id add-health-endpoint \
  --tool claude-code \
  --log-file /path/to/claude-output.log \
  --parser claude-code \
  --lines-changed 42 \
  --validation-result "unit-tests:pass" \
  --validation-result "build:pass"
```

Or provide token counts directly:

```bash
tokenize-bench run record \
  --suite-name my-suite \
  --task-id add-health-endpoint \
  --tool aider \
  --input-tokens 50000 \
  --output-tokens 12000 \
  --lines-changed 35
```

### 4. Generate reports

Scorecard for a single tool:

```bash
tokenize-bench report scorecard --suite my-suite --tool claude-code
```

Compare tools side by side:

```bash
tokenize-bench report compare --suite my-suite --tools claude-code,aider
```

Add `--format json` to any report command for machine-readable output.

## Metrics

| Metric | What it measures |
|---|---|
| **Total tokens** | Input + output tokens for the task |
| **Tokens per LOC** | Tokens per line of code changed in the final diff |
| **Completion score** | % of validation checks that passed (0-100%) |
| **Efficiency score** | Completion score per million tokens — the "bang for your buck" number |
| **Fix-loop overhead** | % of tokens spent on review/fix cycles vs. initial implementation |
| **Planning-to-execution ratio** | Tokens in planning vs. implementation phases |
| **Cost ($)** | Dollar cost based on model pricing |
| **Duration** | Wall-clock time for the run |

### Phase tracking

Track where tokens go across phases (planning, implementation, review):

```bash
tokenize-bench run record \
  --suite-name my-suite \
  --task-id my-task \
  --tool claude-code \
  --input-tokens 100000 \
  --output-tokens 30000 \
  --lines-changed 50 \
  --phase "planning:40000:10000" \
  --phase "implementation:50000:15000" \
  --phase "review:10000:5000"
```

## Supported Parsers

List available token parsers:

```bash
tokenize-bench parsers list
```

Built-in:
- **claude-code** — Parses Claude Code's token usage output (`Total input tokens:`, `Total output tokens:`)

Add custom parsers by subclassing `TokenParser` and registering with `ParserRegistry`.

## Data Storage

Runs are stored in a local SQLite database at `~/.tokenize/tokenize.db`. Override with `--db /path/to/db` on any command.

List recorded runs:

```bash
tokenize-bench run list
tokenize-bench run list --suite my-suite
tokenize-bench run list --tool claude-code
```

## Development

```bash
pip install -e ".[dev]"
pytest
```

139 tests, 92% coverage.

## License

MIT
