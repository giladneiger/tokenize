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
    """

    methodology_name = "claude-code"

    _TOTAL_INPUT_RE = re.compile(r"Total input tokens:\s+([\d,]+)")
    _TOTAL_OUTPUT_RE = re.compile(r"Total output tokens:\s+([\d,]+)")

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
