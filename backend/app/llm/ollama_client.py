"""Local Ollama LLM & Embedding Client using httpx against Ollama REST API.

Supports:
- Structured JSON responses validated with Pydantic schemas + schema-repair retry
- Tool-calling multi-step loops with explicit reasoning trace capture
- Local embeddings via /api/embed with automatic fallback to /api/embeddings
- Live health checks via /api/tags (no fake/simulated fallback outputs)
"""

from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional, Type, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from backend.app.core.config import get_settings
from backend.app.core.logging import logger
from backend.app.llm.base import BaseLLMClient
from backend.app.llm.exceptions import (
    LLMConfigurationError,
    LLMExecutionError,
    LLMOutputValidationError,
    LLMTimeoutError,
    LLMUnavailableError,
)

T = TypeVar("T", bound=BaseModel)


def _strip_json_fences(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.IGNORECASE)
        text = re.sub(r"\s*```$", "", text)
    # Extract outermost JSON object if extra prose surrounds it
    first_brace = text.find("{")
    last_brace = text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        return text[first_brace : last_brace + 1]
    return text.strip()


class OllamaLLMClient(BaseLLMClient):
    """Async HTTP client for a locally hosted Ollama daemon."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        model: Optional[str] = None,
        embedding_model: Optional[str] = None,
        temperature: Optional[float] = None,
        num_ctx: Optional[int] = None,
        max_tokens: Optional[int] = None,
        timeout_seconds: Optional[float] = None,
        max_retries: Optional[int] = None,
    ) -> None:
        settings = get_settings()
        self._provider = (settings.LLM_PROVIDER or "ollama").strip().lower()
        self._base_url = (base_url or settings.ollama_url).rstrip("/")
        self._model = (model or settings.OLLAMA_MODEL or "qwen2.5:7b-instruct").strip()
        self._embedding_model = (embedding_model or settings.EMBEDDING_MODEL or "nomic-embed-text").strip()
        self._temperature = settings.OLLAMA_TEMPERATURE if temperature is None else temperature
        self._num_ctx = settings.OLLAMA_NUM_CTX if num_ctx is None else num_ctx
        self._max_tokens = settings.OLLAMA_MAX_TOKENS if max_tokens is None else max_tokens
        self._timeout = settings.OLLAMA_TIMEOUT_SECONDS if timeout_seconds is None else timeout_seconds
        self._max_retries = settings.OLLAMA_MAX_RETRIES if max_retries is None else max_retries

    @property
    def provider_name(self) -> str:
        return "Ollama Local LLM"

    @property
    def model_name(self) -> str:
        return self._model

    @property
    def embedding_model_name(self) -> str:
        return self._embedding_model

    @property
    def base_url(self) -> str:
        return self._base_url

    def _setup_instructions(self) -> List[str]:
        return [
            f"Start local Ollama daemon: ollama serve (expected at {self._base_url})",
            f"Pull reasoning model: ollama pull {self._model}",
            f"Pull embedding model: ollama pull {self._embedding_model}",
        ]

    @staticmethod
    def _model_matches(target: str, available: List[str]) -> bool:
        t = target.strip().lower()
        for name in available:
            n = name.strip().lower()
            if n == t or n.split(":")[0] == t.split(":")[0] and ":" not in t:
                return True
        return False

    async def health_check(self) -> Dict[str, Any]:
        """Probe Ollama /api/tags to determine live daemon and model availability."""
        if self._provider != "ollama":
            return {
                "status": "configuration_error",
                "provider": self._provider,
                "base_url": self._base_url,
                "llm_model": self._model,
                "embedding_model": self._embedding_model,
                "ollama_reachable": False,
                "llm_model_present": False,
                "embedding_model_present": False,
                "available_models": [],
                "message": f"Unsupported LLM_PROVIDER='{self._provider}'. Expected 'ollama'.",
                "instructions": self._setup_instructions(),
            }

        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                resp = await client.get(f"{self._base_url}/api/tags")
                resp.raise_for_status()
                payload = resp.json()
        except Exception as exc:
            return {
                "status": "offline",
                "provider": self.provider_name,
                "base_url": self._base_url,
                "llm_model": self._model,
                "embedding_model": self._embedding_model,
                "ollama_reachable": False,
                "llm_model_present": False,
                "embedding_model_present": False,
                "available_models": [],
                "message": f"Cannot reach local Ollama daemon at {self._base_url}: {exc}",
                "instructions": self._setup_instructions(),
            }

        models_raw = payload.get("models") or []
        available = [m.get("name") for m in models_raw if m.get("name")]
        llm_ok = self._model_matches(self._model, available)
        emb_ok = self._model_matches(self._embedding_model, available)

        if llm_ok and emb_ok:
            status_val = "ready"
            msg = f"Local Ollama ready ({self._model} & {self._embedding_model})."
        elif llm_ok or emb_ok:
            status_val = "model_missing"
            missing = []
            if not llm_ok:
                missing.append(self._model)
            if not emb_ok:
                missing.append(self._embedding_model)
            msg = f"Ollama daemon reachable, missing local model(s): {', '.join(missing)}."
        else:
            status_val = "model_missing"
            msg = f"Ollama daemon reachable, but neither '{self._model}' nor '{self._embedding_model}' is pulled yet."

        return {
            "status": status_val,
            "provider": self.provider_name,
            "base_url": self._base_url,
            "llm_model": self._model,
            "embedding_model": self._embedding_model,
            "ollama_reachable": True,
            "llm_model_present": llm_ok,
            "embedding_model_present": emb_ok,
            "available_models": available,
            "message": msg,
            "instructions": self._setup_instructions(),
        }

    def _validate_provider(self) -> None:
        if self._provider != "ollama":
            raise LLMConfigurationError(
                f"LLM_PROVIDER is set to '{self._provider}', which is not supported by OllamaLLMClient.",
                instructions=self._setup_instructions(),
            )

    async def _post_chat(self, body: Dict[str, Any]) -> tuple[Dict[str, Any], int]:
        self._validate_provider()
        started = time.monotonic()
        last_exc: Optional[Exception] = None

        for attempt in range(self._max_retries + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout) as client:
                    resp = await client.post(f"{self._base_url}/api/chat", json=body)
                    if resp.status_code == 404:
                        detail_text = resp.text[:300]
                        raise LLMUnavailableError(
                            f"Local Ollama model '{body.get('model')}' is not pulled ({detail_text}).",
                            instructions=self._setup_instructions(),
                            model_missing=str(body.get("model")),
                        )
                    if resp.status_code == 400 and isinstance(body.get("format"), dict):
                        # Older Ollama versions only accept format="json" rather than JSON Schema dict
                        fallback_body = dict(body)
                        fallback_body["format"] = "json"
                        resp = await client.post(f"{self._base_url}/api/chat", json=fallback_body)

                    resp.raise_for_status()
                    data = resp.json()
                    latency_ms = int((time.monotonic() - started) * 1000)
                    return data, latency_ms
            except LLMUnavailableError:
                raise
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(min(2.0, 0.4 * (2**attempt)))
                    continue
                raise LLMUnavailableError(
                    f"Unable to connect to local Ollama daemon at {self._base_url}: {exc}",
                    instructions=self._setup_instructions(),
                ) from exc
            except (httpx.ReadTimeout, httpx.PoolTimeout, asyncio.TimeoutError) as exc:
                last_exc = exc
                if attempt < self._max_retries:
                    await asyncio.sleep(min(3.0, 0.7 * (2**attempt)))
                    continue
                raise LLMTimeoutError(
                    f"Local Ollama model '{self._model}' timed out after {self._timeout}s."
                ) from exc
            except httpx.HTTPStatusError as exc:
                last_exc = exc
                if exc.response.status_code >= 500 and attempt < self._max_retries:
                    await asyncio.sleep(min(3.0, 0.7 * (2**attempt)))
                    continue
                raise LLMExecutionError(
                    f"Ollama HTTP {exc.response.status_code}: {exc.response.text[:300]}",
                    status_code=502,
                    retryable=exc.response.status_code >= 500,
                ) from exc

        raise LLMExecutionError(f"Ollama chat failed: {last_exc}")

    
    async def generate_structured(
        self,
        prompt: str,
        response_schema: Type[T],
        system_instruction: str = "",
        temperature: Optional[float] = None,
        max_output_tokens: Optional[int] = None,
    ) -> tuple[T, Dict[str, Any]]:
        schema_json = response_schema.model_json_schema()
        schema_prompt = (
            f"{prompt}\n\n"
            "Return ONLY a single valid JSON object conforming strictly to this JSON Schema "
            f"({response_schema.__name__}):\n"
            f"{json.dumps(schema_json, ensure_ascii=False)}"
        )

        messages: List[Dict[str, Any]] = []
        if system_instruction:
            messages.append({"role": "system", "content": system_instruction})
        messages.append({"role": "user", "content": schema_prompt})

        temp_val = self._temperature if temperature is None else temperature
        num_predict = self._max_tokens if max_output_tokens is None else max_output_tokens

        body = {
            "model": self._model,
            "messages": messages,
            "stream": False,
            "format": schema_json,
            "options": {
                "temperature": temp_val,
                "num_ctx": self._num_ctx,
                "num_predict": num_predict,
            },
        }

        last_validation_err: Optional[Exception] = None
        total_latency = 0

        # Initial attempt + 1 schema-repair retry if JSON fails validation
        for repair_idx in range(2):
            data, latency_ms = await self._post_chat(body)
            total_latency += latency_ms
            msg = data.get("message") or {}
            raw_content = (msg.get("content") or "").strip()

            logger.info(
                "Ollama structured response diagnostics schema=%s done_reason=%s "
                "eval_count=%s prompt_eval_count=%s raw_chars=%s raw_preview=%s",
                response_schema.__name__,
                data.get("done_reason"),
                data.get("eval_count"),
                data.get("prompt_eval_count"),
                len(raw_content),
                raw_content[:1500],
            )

            cleaned = _strip_json_fences(raw_content)

            try:
                parsed_dict = json.loads(cleaned)
                validated = response_schema.model_validate(parsed_dict)
                prompt_tokens = int(data.get("prompt_eval_count") or 0)
                output_tokens = int(data.get("eval_count") or 0)
                usage = {
                    "provider": "ollama",
                    "model": data.get("model") or self._model,
                    "latency_ms": total_latency,
                    "prompt_tokens": prompt_tokens,
                    "output_tokens": output_tokens,
                    "total_tokens": prompt_tokens + output_tokens,
                    "attempt": repair_idx + 1,
                }
                logger.info(
                    "Ollama structured call succeeded model=%s schema=%s latency_ms=%s tokens=%s",
                    self._model,
                    response_schema.__name__,
                    total_latency,
                    usage["total_tokens"],
                )
                return validated, usage

            except (json.JSONDecodeError, ValidationError) as exc:
                last_validation_err = exc
                logger.warning(
                    "Ollama structured parse/validation failed schema=%s attempt=%s err=%s",
                    response_schema.__name__,
                    repair_idx + 1,
                    str(exc)[:300],
                )

                if repair_idx == 0:
                    messages.append({"role": "assistant", "content": raw_content[:3000]})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                f"Your JSON failed validation ({str(exc)[:350]}). "
                                "Fix the structure and return ONLY valid JSON matching the schema."
                            ),
                        }
                    )
                    body["messages"] = messages

        raise LLMOutputValidationError(
            f"Ollama returned invalid structured output for {response_schema.__name__}: {last_validation_err}"
        )


    async def generate_with_tools(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]],
        tool_executor: Callable[[str, Dict[str, Any]], Awaitable[Any]],
        response_schema: Optional[Type[T]] = None,
        max_steps: int = 4,
    ) -> tuple[Any, Dict[str, Any], List[Dict[str, Any]]]:
        """Run multi-step Ollama tool-calling loop and capture reasoning trace."""
        convo = [dict(m) for m in messages]
        trace: List[Dict[str, Any]] = []
        usage_acc = {
            "provider": "ollama",
            "model": self._model,
            "latency_ms": 0,
            "prompt_tokens": 0,
            "output_tokens": 0,
            "total_tokens": 0,
            "calls": 0,
        }

        for step in range(max_steps):
            body: Dict[str, Any] = {
                "model": self._model,
                "messages": convo,
                "stream": False,
                "tools": tools,
                "options": {
                    "temperature": self._temperature,
                    "num_ctx": self._num_ctx,
                    "num_predict": self._max_tokens,
                },
            }
            data, latency_ms = await self._post_chat(body)
            usage_acc["calls"] += 1
            usage_acc["latency_ms"] += latency_ms
            usage_acc["prompt_tokens"] += int(data.get("prompt_eval_count") or 0)
            usage_acc["output_tokens"] += int(data.get("eval_count") or 0)
            usage_acc["total_tokens"] = usage_acc["prompt_tokens"] + usage_acc["output_tokens"]

            assistant_msg = data.get("message") or {}
            tool_calls = assistant_msg.get("tool_calls") or []
            convo.append(assistant_msg)

            if not tool_calls:
                content = (assistant_msg.get("content") or "").strip()
                trace.append({"step": step + 1, "action": "final_answer", "summary": content[:250]})
                if response_schema is not None:
                    try:
                        parsed = json.loads(_strip_json_fences(content))
                        return response_schema.model_validate(parsed), usage_acc, trace
                    except Exception:
                        # Ask structured pass using accumulated context
                        joined = "\n\n".join(
                            f"{m.get('role')}: {str(m.get('content', ''))[:3000]}" for m in convo[-6:]
                        )
                        structured, s_usage = await self.generate_structured(
                            prompt=joined,
                            response_schema=response_schema,
                        )
                        usage_acc["calls"] += 1
                        usage_acc["total_tokens"] += int(s_usage.get("total_tokens") or 0)
                        return structured, usage_acc, trace
                return content, usage_acc, trace

            for tc in tool_calls:
                fn = tc.get("function") or {}
                fn_name = fn.get("name") or ""
                raw_args = fn.get("arguments") or {}
                if isinstance(raw_args, str):
                    try:
                        raw_args = json.loads(raw_args)
                    except json.JSONDecodeError:
                        raw_args = {}
                try:
                    tool_result = await tool_executor(fn_name, raw_args)
                    result_str = (
                        tool_result
                        if isinstance(tool_result, str)
                        else json.dumps(tool_result, ensure_ascii=False)[:6000]
                    )
                    trace.append(
                        {
                            "step": step + 1,
                            "action": "tool_call",
                            "tool": fn_name,
                            "arguments": raw_args,
                            "status": "ok",
                        }
                    )
                except Exception as exc:
                    result_str = json.dumps({"error": str(exc)})
                    trace.append(
                        {
                            "step": step + 1,
                            "action": "tool_call",
                            "tool": fn_name,
                            "arguments": raw_args,
                            "status": "error",
                            "error": str(exc),
                        }
                    )
                convo.append({"role": "tool", "content": result_str})

        if response_schema is not None:
            joined = "\n\n".join(f"{m.get('role')}: {str(m.get('content', ''))[:3000]}" for m in convo[-6:])
            structured, s_usage = await self.generate_structured(
                prompt=joined,
                response_schema=response_schema,
            )
            usage_acc["calls"] += 1
            usage_acc["total_tokens"] += int(s_usage.get("total_tokens") or 0)
            return structured, usage_acc, trace
        return "", usage_acc, trace

    async def generate_embeddings(
        self,
        texts: List[str],
        model: Optional[str] = None,
    ) -> List[List[float]]:
        """Generate dense vector embeddings locally via Ollama /api/embed (or /api/embeddings fallback)."""
        self._validate_provider()
        if not texts:
            return []
        emb_model = (model or self._embedding_model).strip()

        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    f"{self._base_url}/api/embed",
                    json={"model": emb_model, "input": texts},
                )
                if resp.status_code == 404:
                    # Try legacy /api/embeddings per text in case older Ollama is installed
                    vectors: List[List[float]] = []
                    for text in texts:
                        legacy_resp = await client.post(
                            f"{self._base_url}/api/embeddings",
                            json={"model": emb_model, "prompt": text},
                        )
                        if legacy_resp.status_code == 404:
                            raise LLMUnavailableError(
                                f"Local Ollama embedding model '{emb_model}' is not installed.",
                                instructions=self._setup_instructions(),
                                model_missing=emb_model,
                            )
                        legacy_resp.raise_for_status()
                        vec = legacy_resp.json().get("embedding") or []
                        vectors.append([float(v) for v in vec])
                    return vectors

                resp.raise_for_status()
                data = resp.json()
                embeddings = data.get("embeddings") or []
                if len(embeddings) != len(texts):
                    raise LLMExecutionError(
                        f"Ollama /api/embed returned {len(embeddings)} vectors for {len(texts)} inputs."
                    )
                return [[float(v) for v in vec] for vec in embeddings]
        except LLMUnavailableError:
            raise
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            raise LLMUnavailableError(
                f"Unable to reach local Ollama daemon at {self._base_url} for embeddings: {exc}",
                instructions=self._setup_instructions(),
            ) from exc
        except (httpx.ReadTimeout, httpx.PoolTimeout, asyncio.TimeoutError) as exc:
            raise LLMTimeoutError(f"Ollama embedding request timed out after {self._timeout}s.") from exc
        except httpx.HTTPStatusError as exc:
            raise LLMExecutionError(
                f"Ollama embedding HTTP {exc.response.status_code}: {exc.response.text[:250]}",
                status_code=502,
            ) from exc


_default_ollama_client: Optional[OllamaLLMClient] = None


def get_ollama_client() -> OllamaLLMClient:
    global _default_ollama_client
    if _default_ollama_client is None:
        _default_ollama_client = OllamaLLMClient()
    return _default_ollama_client
