from abc import ABC, abstractmethod
from typing import Literal

from app.schemas.conversation import ExtractionContext, PreferenceExtraction

ProviderErrorCode = Literal[
    "not_configured", "timeout", "rate_limit", "provider_error", "invalid_response",
]


class ProviderError(Exception):
    """Only a safe code crosses the provider boundary; never raw provider text."""

    def __init__(self, code: ProviderErrorCode):
        self.code = code
        super().__init__(code)


class PreferenceProvider(ABC):
    @abstractmethod
    def extract(self, message: str, context: ExtractionContext) -> PreferenceExtraction:
        """Extract explicit preferences; do not generate travel offers or answers."""

    def word(self, message, context, questions):
        """Optional style-only capability; callers provide deterministic fallback."""
        raise NotImplementedError


class PresentationProvider(ABC):
    @abstractmethod
    def present(self, result):
        """Select grounded highlights from validated proposals, without changing them."""
