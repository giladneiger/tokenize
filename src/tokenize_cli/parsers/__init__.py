"""Token parser registry."""

from __future__ import annotations

from typing import Type

from tokenize_cli.parsers.base import TokenParser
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

__all__ = ["ParserRegistry", "TokenParser", "ClaudeCodeParser"]
