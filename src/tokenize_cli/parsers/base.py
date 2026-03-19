"""Base class for token parsers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from tokenize_cli.models import TokenUsage


class TokenParser(ABC):
    """Abstract base class for tool-specific token parsers.

    Each parser knows how to extract total token usage from a specific
    AI coding tool's output. Phase-level breakdowns are not part of the
    parser interface — they are supplied manually via the CLI because
    tools do not emit structured phase markers.
    """

    tool_name: str  # Must be set by subclasses

    @abstractmethod
    def parse(self, log_text: str) -> TokenUsage:
        """Parse total token usage from tool output.

        Args:
            log_text: The raw text output from the tool's session.

        Returns:
            TokenUsage with input and output token counts.

        Raises:
            ValueError: If token information cannot be extracted.
        """
        ...
