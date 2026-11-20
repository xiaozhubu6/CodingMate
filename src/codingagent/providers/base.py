"""Provider boundary: one streaming interface over every model backend."""

from __future__ import annotations

from typing import Iterator, Protocol

from codingagent.models import ModelEvent, ModelRequest


class ProviderError(RuntimeError):
    """A failure the UI can show verbatim."""

    def __init__(self, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.retryable = retryable


class Provider(Protocol):
    name: str

    def stream(self, request: ModelRequest) -> Iterator[ModelEvent]:
        """Yield normalized events until the response is complete."""
        ...
