"""Structured Local LLM Exceptions with clear 503/504/502 HTTP semantics."""

from __future__ import annotations

from typing import List, Optional


class LLMExecutionError(RuntimeError):
    """Base error for local LLM execution failures."""

    def __init__(
        self,
        message: str,
        status_code: int = 502,
        retryable: bool = False,
        instructions: Optional[List[str]] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.retryable = retryable
        self.instructions = instructions or []


class LLMConfigurationError(LLMExecutionError):
    """Raised when local LLM configuration is missing or invalid."""

    def __init__(self, message: str, instructions: Optional[List[str]] = None) -> None:
        super().__init__(message, status_code=503, retryable=False, instructions=instructions)


class LLMUnavailableError(LLMExecutionError):
    """Raised when the local Ollama server or required model is unavailable."""

    def __init__(
        self,
        message: Optional[str] = None,
        instructions: Optional[List[str]] = None,
        model_missing: Optional[str] = None,
    ) -> None:
        default_msg = (
            "Local Ollama LLM service is unavailable. Ensure Ollama is running locally "
            "and required models are pulled."
        )
        default_steps = instructions or [
            "Start Ollama locally: ollama serve",
            "Pull the chat/reasoning model: ollama pull qwen2.5:7b-instruct",
            "Pull the embedding model: ollama pull nomic-embed-text",
        ]
        super().__init__(
            message or default_msg,
            status_code=503,
            retryable=True,
            instructions=default_steps,
        )
        self.model_missing = model_missing


class LLMTimeoutError(LLMExecutionError):
    """Raised when local LLM inference exceeds configured timeout."""

    def __init__(self, message: str = "Local LLM request timed out.") -> None:
        super().__init__(message, status_code=504, retryable=True)


class LLMOutputValidationError(LLMExecutionError):
    """Raised when the model returns malformed JSON or violates the expected Pydantic schema."""

    def __init__(self, message: str) -> None:
        super().__init__(message, status_code=502, retryable=False)
