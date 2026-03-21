# tests/test_parsers.py
"""Tests for token parser system."""

import pytest
from pathlib import Path
from tokenize_cli.parsers.base import TokenParser
from tokenize_cli.models import TokenUsage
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

    def test_methodology_name(self):
        assert ClaudeCodeParser.methodology_name == "claude-code"

    def test_parse_ignores_non_total_token_lines(self):
        """Ensure only 'Total' lines are matched, not partial matches."""
        log_text = (
            "Some random tokens: 999\n"
            "Total input tokens: 150,000\n"
            "Total output tokens: 45,000\n"
        )
        parser = ClaudeCodeParser()
        usage = parser.parse(log_text)
        assert usage.input_tokens == 150_000
        assert usage.output_tokens == 45_000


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
            methodology_name = "my-custom-tool"

            def parse(self, log_text: str) -> TokenUsage:
                return TokenUsage(input_tokens=0, output_tokens=0)

        ParserRegistry.register(MyParser)
        parser = ParserRegistry.get("my-custom-tool")
        assert isinstance(parser, MyParser)

        # Clean up to avoid polluting other tests
        ParserRegistry._registry.pop("my-custom-tool", None)
