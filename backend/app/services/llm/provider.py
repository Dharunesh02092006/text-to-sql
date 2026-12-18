"""LLM provider interface/protocol.

Implementations must never log API keys or raw prompts, and must surface
unavailability as a clear status rather than silently substituting another
model.
"""

from typing import Optional, Protocol, runtime_checkable


class LLMAuthenticationError(RuntimeError):
    """Raised when a configured model endpoint rejects authentication."""


class LLMResponseTruncatedError(RuntimeError):
    """Raised when the model exhausts its response token limit."""


@runtime_checkable
class LLMProvider(Protocol):
    """A conversational language model provider."""

    @property
    def name(self) -> str:  # pragma: no cover - interface
        ...

    @property
    def is_available(self) -> bool:  # pragma: no cover - interface
        ...

    def chat(
        self,
        messages: list[dict],
        temperature: float = 0.2,
        max_tokens: Optional[int] = None,
    ) -> str:  # pragma: no cover - interface
        """Return the assistant's final text response."""

    def health(self) -> dict:  # pragma: no cover - interface
        """Return {available: bool, detail: str}."""
