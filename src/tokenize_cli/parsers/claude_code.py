"""Token parser for Claude Code CLI output."""

from __future__ import annotations

import json
import re

from tokenize_cli.models import TokenUsage
from tokenize_cli.parsers.base import TokenParser


class ClaudeCodeParser(TokenParser):
    """Parses token usage from Claude Code CLI output.

    Supports two formats:
    1. JSON output (--output-format json): parses usage.input_tokens and
       usage.output_tokens, including cache tokens in the input total.
    2. Text output: matches "Total input tokens:" / "Total output tokens:" lines.
    """

    methodology_name = "claude-code"

    _TOTAL_INPUT_RE = re.compile(r"Total input tokens:\s+([\d,]+)")
    _TOTAL_OUTPUT_RE = re.compile(r"Total output tokens:\s+([\d,]+)")

    @staticmethod
    def _parse_int(s: str) -> int:
        """Parse an integer from a string, stripping commas."""
        return int(s.replace(",", ""))

    def _try_parse_json(self, log_text: str) -> TokenUsage | None:
        """Try to parse JSON output format from Claude Code.

        Handles cases where stderr is appended after JSON by trying to find
        and parse the first complete JSON object in the text.
        """
        # Try the full text first
        for candidate in [log_text.strip(), *log_text.strip().split("\n")]:
            try:
                data = json.loads(candidate.strip())
                if isinstance(data, dict) and "usage" in data:
                    break
            except (json.JSONDecodeError, ValueError):
                continue
        else:
            return None

        usage = data.get("usage")
        if not usage:
            return None

        input_tokens = usage.get("input_tokens", 0)
        cache_creation = usage.get("cache_creation_input_tokens", 0)
        cache_read = usage.get("cache_read_input_tokens", 0)
        output_tokens = usage.get("output_tokens", 0)

        total_input = input_tokens + cache_creation + cache_read
        return TokenUsage(input_tokens=total_input, output_tokens=output_tokens)

    def parse(self, log_text: str) -> TokenUsage:
        # Try JSON format first
        result = self._try_parse_json(log_text)
        if result is not None:
            return result

        # Fall back to text format
        input_match = self._TOTAL_INPUT_RE.search(log_text)
        if not input_match:
            raise ValueError(
                "Could not find input tokens in output. "
                "Expected JSON with 'usage' field, or a line matching: "
                "Total input tokens: <number>"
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
