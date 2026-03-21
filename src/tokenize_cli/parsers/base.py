"""Base class for token parsers."""

from __future__ import annotations

from abc import ABC, abstractmethod

from tokenize_cli.models import TokenUsage


class TokenParser(ABC):
    """Abstract base class for methodology-specific token parsers.

    Each parser knows how to extract total token usage from a specific
    AI coding methodology's output. Phase-level breakdowns are not part of the
    parser interface — they are supplied manually via the CLI because
    methodologies do not emit structured phase markers.
    """

    methodology_name: str  # Must be set by subclasses

    @abstractmethod
    def parse(self, log_text: str) -> TokenUsage:
        """Parse total token usage from methodology output.

        Args:
            log_text: The raw text output from the methodology's session.

        Returns:
            TokenUsage with input and output token counts.

        Raises:
            ValueError: If token information cannot be extracted.
        """
        ...
