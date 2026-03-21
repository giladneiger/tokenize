# tokenize-bench

Benchmark and compare token efficiency across AI coding methodologies.

There's no standard way to measure whether a methodology like Claude Code with trycycle, ralph-loop, or bmad prompting is actually cost-efficient. **tokenize-bench** fills that gap: define benchmark tasks, run them through different methodologies, and get a scorecard comparing cost, performance, and efficiency.

## How It Works

tokenize-bench follows a simple loop:

```
Define tasks  →  Run methodology  →  Capture tokens  →  Validate output  →  Score & compare
```

**1. You define benchmark tasks** in a YAML file — each task has a description (the prompt), validation checks (automated tests that define "done correctly"), and methodology commands (how to invoke each AI methodology).

**2. tokenize-bench executes the methodology** as a subprocess inside your target repo. Before running, it snapshots the git HEAD. After the methodology finishes, it diffs against the snapshot to count lines changed.

**3. Token usage is parsed from the methodology's output.** Each AI methodology reports tokens differently — tokenize-bench uses a pluggable parser system. A Claude Code parser ships built-in; adding new parsers is one class.

**4. Validation checks run automatically.** These are shell commands you define per task (e.g., `pytest tests/`, `npm test`, `cargo build`). Each check passes or fails. The completion score is the percentage that passed.

**5. Everything is recorded to a local SQLite database.** You can then generate scorecards and side-by-side comparisons across methodologies, with metrics like efficiency score (completion per million tokens), cost, tokens per line of code, and more.

### The key insight

Raw token count is meaningless without knowing whether the output actually works. A methodology that uses 10,000 tokens but produces broken code is worse than one that uses 100,000 tokens and passes all tests. The **efficiency score** (completion score / tokens * 1M) captures this — it's the single "bang for your buck" number.

## Install

```bash
pip install -e .
```

Requires Python 3.11+.

## Running with Claude Code

### Step 1: Create a target repo with a task and tests

You need a git repo with pre-written tests that define what "done" looks like. The AI methodology's job is to write code that makes those tests pass.

```bash
mkdir my-benchmark-repo && cd my-benchmark-repo && git init

# Write the app skeleton
cat > app.py << 'EOF'
from flask import Flask
app = Flask(__name__)

@app.route("/")
def index():
    return {"message": "hello"}
EOF

# Write the validation test (this is what the AI methodology must make pass)
mkdir tests
cat > tests/test_health.py << 'EOF'
def test_health_endpoint():
    from app import app
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json()["status"] == "ok"
EOF

git add -A && git commit -m "initial"
```

### Step 2: Define the benchmark suite

Create `suite.yaml`:

```yaml
name: flask-benchmark
description: Flask API coding tasks
repo_url: https://github.com/you/my-benchmark-repo

tasks:
  - id: add-health-endpoint
    description: Add a /health endpoint returning {"status":"ok"}
    spec: |
      Add a /health endpoint to the Flask app in app.py that returns
      {"status": "ok"} with a 200 status code.
    validation_checks:
      - name: health-test
        command: python -m pytest tests/test_health.py -v
        timeout_seconds: 30
    methodology_commands:
      claude-code: "claude -p {spec} --output-format text"
```

The `{spec}` placeholder is replaced with the task's spec text (safely shell-quoted) when the methodology is invoked.

Validate it:

```bash
tokenize-bench suite validate suite.yaml
```

### Step 3: Run the benchmark

```bash
tokenize-bench run execute \
  --suite-file suite.yaml \
  --task add-health-endpoint \
  --methodology claude-code \
  --repo /path/to/my-benchmark-repo
```

What happens under the hood:

1. Loads the suite, finds the task
2. Records the current git HEAD as baseline
3. Runs `claude -p '<the spec text>' --output-format text` as a subprocess in the repo directory
4. Parses Claude Code's output for `Total input tokens:` and `Total output tokens:` lines
5. Runs `python -m pytest tests/test_health.py -v` and records pass/fail
6. Runs `git diff --numstat <baseline> HEAD` to count lines changed
7. Records everything (tokens, lines changed, validation results, wall-clock time) to the database

Or run all tasks in a suite at once:

```bash
tokenize-bench run execute-suite \
  --suite-file suite.yaml \
  --methodology claude-code \
  --repo /path/to/my-benchmark-repo
```

### Step 4: View the scorecard

```bash
tokenize-bench report scorecard \
  --suite flask-benchmark \
  --methodology claude-code \
  --input-price 3.0 \
  --output-price 15.0
```

```
        Scorecard: claude-code
┏━━━━━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━┓
┃ Metric                   ┃    Value ┃
┡━━━━━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━┩
│ Total Runs               │        1 │
│ Avg Total Tokens         │   97,000 │
│ Avg Completion Score     │   100.0% │
│ Avg Tokens/LOC           │ 19,400.0 │
│ Avg Efficiency Score     │    10.31 │
│ Avg Cost                 │    $0.43 │
│ Fix-Loop Overhead        │    12.4% │
│ Planning/Execution Ratio │    66.7% │
│ Full Pass Rate           │   100.0% │
│ Avg Duration             │    45.2s │
└──────────────────────────┴──────────┘
```

## Running with Other AI Methodologies

The methodology command is just a shell command with a `{spec}` placeholder. You can benchmark any CLI methodology:

```yaml
methodology_commands:
  # Claude Code
  claude-code: "claude -p {spec} --output-format text"

  # Aider
  aider: "aider --message {spec}"

  # Codex CLI
  codex: "codex {spec}"

  # Any custom script
  my-methodology: "./run-my-methodology.sh {spec}"
```

To add token parsing for a new methodology, subclass `TokenParser`:

```python
from tokenize_cli.parsers.base import TokenParser
from tokenize_cli.models import TokenUsage

class MyMethodologyParser(TokenParser):
    methodology_name = "my-methodology"

    def parse(self, log_text: str) -> TokenUsage:
        # Extract token counts from your methodology's output
        return TokenUsage(input_tokens=..., output_tokens=...)
```

Register it in `parsers/__init__.py` and it's available everywhere.

If your methodology doesn't report tokens in its output, you can record runs manually instead:

```bash
tokenize-bench run record \
  --suite flask-benchmark \
  --task add-health-endpoint \
  --methodology my-methodology \
  --input-tokens 50000 \
  --output-tokens 12000 \
  --lines-changed 35 \
  --validation-result "health-test:pass"
```

## Comparing Methodologies

The real value comes from running the same tasks across different methodologies and comparing:

```bash
tokenize-bench report compare \
  --suite flask-benchmark \
  --methodologies claude-code,aider \
  --input-price 3.0 \
  --output-price 15.0
```

```
          Methodology Comparison
┏━━━━━━━━━━━━━━━━━━━━━━┳━━━━━━━━━━━━━┳━━━━━━━━━┓
┃ Metric               ┃ claude-code ┃   aider ┃
┡━━━━━━━━━━━━━━━━━━━━━━╇━━━━━━━━━━━━━╇━━━━━━━━━┩
│ Avg Total Tokens     │      97,000 │  53,000 │
│ Avg Completion Score │      100.0% │  100.0% │
│ Avg Efficiency Score │       10.31 │   18.87 │
│ Avg Cost             │       $0.43 │   $0.26 │
│ Fix-Loop Overhead    │       12.4% │    0.0% │
│ Planning/Exec Ratio  │       66.7% │    0.0% │
│ Full Pass Rate       │      100.0% │  100.0% │
└──────────────────────┴─────────────┴─────────┘
```

Add `--format json` for machine-readable output.

## Metrics

| Metric | What it measures | Why it matters |
|---|---|---|
| **Total tokens** | Input + output tokens for the task | Raw cost driver |
| **Tokens per LOC** | Tokens per line of code in the final diff | Penalizes throwaway code and churn |
| **Completion score** | % of validation checks that passed (0-100%) | Did the methodology actually do the job? |
| **Efficiency score** | Completion score per million tokens | The single "bang for your buck" number |
| **Fix-loop overhead** | % of tokens spent in review/fix phases | How much rework was needed |
| **Planning-to-execution ratio** | Planning tokens vs. implementation tokens | Where the token budget goes |
| **Cost ($)** | Dollar cost based on model pricing | What you actually pay |
| **Duration** | Wall-clock time for the run | How long you waited |

### Phase tracking

Track where tokens go across phases (planning, implementation, review). This reveals whether a methodology front-loads planning tokens to save on fix cycles:

```bash
tokenize-bench run record \
  --suite my-suite \
  --task my-task \
  --methodology claude-code \
  --input-tokens 100000 \
  --output-tokens 30000 \
  --lines-changed 50 \
  --phase "planning:40000:10000" \
  --phase "implementation:50000:15000" \
  --phase "review:10000:5000"
```

## Supported Parsers

```bash
tokenize-bench parsers list
```

Built-in:
- **claude-code** — Parses `Total input tokens:` and `Total output tokens:` lines from Claude Code output

## Data Storage

Runs are stored in a local SQLite database at `~/.tokenize/tokenize.db`. Override with `--db /path/to/db` on any command.

```bash
tokenize-bench run list
tokenize-bench run list --suite my-suite
tokenize-bench run list --methodology claude-code
```

## Development

```bash
pip install -e ".[dev]"
pytest
```

139 tests, 92% coverage.

## License

MIT
