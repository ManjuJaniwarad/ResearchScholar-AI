"""Abstract provider-agnostic LLM client interface."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Dict, List, Optional, Type, TypeVar

from pydantic import BaseModel

T = TypeVar("T", bound=BaseModel)


class BaseLLMClient(ABC):
    @property
    @abstractmethod
    def provider_name(self) -> str: ...

    @property
    @abstractmethod
    def model_name(self) -> str: ...

    @abstractmethod
    async def health_check(self) -> Dict[str, Any]: ...

    @abstractmethod
    async def generate_structured(
        self,
        prompt: str,
        response_schema: Type[T],
        system_instruction: str = "",
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
    ) -> tuple[T, Dict[str, Any]]: ...

    @abstractmethod
    async def generate_embeddings(
        self,
        texts: List[str],
        model: Optional[str] = None,
    ) -> List[List[float]]: ...

    @abstractmethod
    async def generate_with_tools(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        tool_executor: Callable[[str, Dict[str, Any]], Awaitable[Any]],
        response_schema: Optional[Type[T]] = None,
        max_steps: int = 4,
    ) -> tuple[Any, Dict[str, Any], List[Dict[str, Any]]]: ...

    def truncate_context(self, text: str, max_chars: int = 48000) -> str:
        if not text:
            return ""
        if len(text) <= max_chars:
            return text
        half = max_chars // 2 - 40
        return (
            text[:half]
            + "\n\n[... middle section omitted to respect local model context window ...]\n\n"
            + text[-half:]
        )
