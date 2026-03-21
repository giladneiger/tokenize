"""Token parser registry."""

from __future__ import annotations

from typing import Type

from tokenize_cli.parsers.base import TokenParser
from tokenize_cli.parsers.claude_code import ClaudeCodeParser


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


# Auto-register built-in parsers
ParserRegistry.register(ClaudeCodeParser)

__all__ = ["ParserRegistry", "TokenParser", "ClaudeCodeParser"]
