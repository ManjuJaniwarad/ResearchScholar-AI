"""Local LLM Provider Interface and Exceptions."""

from backend.app.llm.base import BaseLLMClient
from backend.app.llm.exceptions import (
    LLMConfigurationError,
    LLMExecutionError,
    LLMOutputValidationError,
    LLMTimeoutError,
    LLMUnavailableError,
)
from backend.app.llm.ollama_client import OllamaLLMClient, get_ollama_client

__all__ = [
    "BaseLLMClient",
    "OllamaLLMClient",
    "get_ollama_client",
    "LLMConfigurationError",
    "LLMExecutionError",
    "LLMOutputValidationError",
    "LLMTimeoutError",
    "LLMUnavailableError",
]
