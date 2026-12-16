from __future__ import annotations

import json
import logging
import os
from contextlib import suppress
from typing import Any

import litellm
from pydantic import BaseModel, ValidationError
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from apps.api.config import settings
from apps.api.observability.tracing import observe

logger = logging.getLogger(__name__)

with suppress(Exception):
    litellm.drop_params = True

os.environ.setdefault("OLLAMA_API_BASE", settings.ollama_base_url)

try:
    from litellm.exceptions import APIConnectionError, RateLimitError, Timeout
except Exception:  # noqa: BLE001
    RateLimitError = type("RateLimitError", (Exception,), {})  # type: ignore[misc]
    APIConnectionError = type("APIConnectionError", (Exception,), {})  # type: ignore[misc]
    Timeout = type("Timeout", (Exception,), {})  # type: ignore[misc]


class LLMGateway:
    def __init__(self) -> None:
        self.settings = settings
        self.router_model = settings.llm_router_model
        self.synth_model = settings.llm_synth_model
        self.judge_model = settings.llm_judge_model
        self.fallbacks = self._build_fallbacks()
        self.timeout = 60.0

        if settings.groq_api_key:
            os.environ["GROQ_API_KEY"] = settings.groq_api_key.get_secret_value()
        if settings.cerebras_api_key:
            os.environ["CEREBRAS_API_KEY"] = settings.cerebras_api_key.get_secret_value()
        if settings.openrouter_api_key:
            os.environ["OPENROUTER_API_KEY"] = settings.openrouter_api_key.get_secret_value()
        if settings.langfuse_public_key:
            os.environ["LANGFUSE_PUBLIC_KEY"] = settings.langfuse_public_key.get_secret_value()
        if settings.langfuse_secret_key:
            os.environ["LANGFUSE_SECRET_KEY"] = settings.langfuse_secret_key.get_secret_value()

    def _build_fallbacks(self) -> list[str]:
        fallbacks = [f"ollama/{self.settings.ollama_model}"]
        return fallbacks

    def _model_for_role(self, role: str) -> str:
        return {
            "router": self.router_model,
            "synth": self.synth_model,
            "judge": self.judge_model,
        }.get(role, self.synth_model)

    # ------------------------------------------------------------------
    # Sync calls
    # ------------------------------------------------------------------
    @retry(
        retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    def _call_sync(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        timeout: float,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout": timeout,
            "fallbacks": self.fallbacks,
            "num_retries": 0,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return litellm.completion(**kwargs)
    
    @observe(name="llm_complete", capture_input=True)
    def complete(
        self,
        messages: list[dict[str, Any]],
        *,
        model_role: str = "synth",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
        timeout: float | None = None,
    ) -> str:
        model = self._model_for_role(model_role)
        timeout = timeout or self.timeout
        try:
            response = self._call_sync(
                model, messages, temperature, max_tokens, json_mode, timeout
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM call failed (%s): %s", model, exc)
            raise
        self._log_usage(response, model)
        content = response.choices[0].message.content
        return content or ""

    def complete_json(
        self,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        *,
        model_role: str = "synth",
        max_retries: int = 2,
        **kwargs: Any,
    ) -> BaseModel:
        """Call the LLM in JSON mode and validate against a Pydantic schema."""
        current_messages = list(messages)
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                raw = self.complete(
                    current_messages,
                    model_role=model_role,
                    json_mode=True,
                    **kwargs,
                )
                logger.debug("Raw LLM response: %s", raw)
                data = json.loads(raw)
                return schema.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
                logger.warning(
                    "JSON validation failed (attempt %d): %s", attempt + 1, exc
                )
                current_messages = current_messages + [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": (
                            f"Your output failed validation: {exc}. "
                            "Return valid JSON matching the schema."
                        ),
                    },
                ]

        raise ValueError(
            f"Failed to get valid JSON after {max_retries + 1} attempts: "
            f"{last_error}"
        )

    # ------------------------------------------------------------------
    # Async calls
    # ------------------------------------------------------------------
    @retry(
        retry=retry_if_exception_type((RateLimitError, APIConnectionError, Timeout)),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        stop=stop_after_attempt(3),
        reraise=True,
    )
    async def _call_async(
        self,
        model: str,
        messages: list[dict[str, Any]],
        temperature: float,
        max_tokens: int,
        json_mode: bool,
        timeout: float,
    ) -> Any:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "timeout": timeout,
            "fallbacks": self.fallbacks,
            "num_retries": 0,
        }
        if json_mode:
            kwargs["response_format"] = {"type": "json_object"}
        return await litellm.acompletion(**kwargs)

    @observe(name="llm_complete", capture_input=True)
    async def acomplete(
        self,
        messages: list[dict[str, Any]],
        *,
        model_role: str = "synth",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        json_mode: bool = False,
        timeout: float | None = None,
    ) -> str:
        model = self._model_for_role(model_role)
        timeout = timeout or self.timeout
        try:
            response = await self._call_async(
                model, messages, temperature, max_tokens, json_mode, timeout
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM call failed (%s): %s", model, exc)
            raise
        self._log_usage(response, model)
        content = response.choices[0].message.content
        return content or ""

    async def acomplete_stream(
        self,
        messages: list[dict[str, Any]],
        *,
        model_role: str = "synth",
        temperature: float = 0.2,
        max_tokens: int = 1024,
        timeout: float | None = None,
    ):
        """Stream tokens from the LLM."""
        model = self._model_for_role(model_role)
        timeout = timeout or self.timeout
        try:
            response = await litellm.acompletion(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                timeout=timeout,
                stream=True,
                fallbacks=self.fallbacks,
                num_retries=0,
            )
        except Exception as exc:  # noqa: BLE001
            logger.error("LLM stream failed (%s): %s", model, exc)
            raise

        async for chunk in response:
            try:
                delta = chunk.choices[0].delta.content
            except (AttributeError, IndexError, KeyError, TypeError):
                delta = None
            if delta:
                yield delta

    async def acomplete_json(
        self,
        messages: list[dict[str, Any]],
        schema: type[BaseModel],
        *,
        model_role: str = "synth",
        max_retries: int = 2,
        **kwargs: Any,
    ) -> BaseModel:
        current_messages = list(messages)
        last_error: Exception | None = None

        for attempt in range(max_retries + 1):
            try:
                raw = await self.acomplete(
                    current_messages,
                    model_role=model_role,
                    json_mode=True,
                    **kwargs,
                )
                data = json.loads(raw)
                return schema.model_validate(data)
            except (json.JSONDecodeError, ValidationError) as exc:
                last_error = exc
                logger.warning(
                    "JSON validation failed (attempt %d): %s", attempt + 1, exc
                )
                current_messages = current_messages + [
                    {"role": "assistant", "content": raw},
                    {
                        "role": "user",
                        "content": (
                            f"Your output failed validation: {exc}. "
                            "Return valid JSON matching the schema."
                        ),
                    },
                ]

        raise ValueError(
            f"Failed to get valid JSON after {max_retries + 1} attempts: "
            f"{last_error}"
        )

    # ------------------------------------------------------------------
    # Usage logging
    # ------------------------------------------------------------------
    def _log_usage(self, response: Any, model: str) -> None:
        usage = getattr(response, "usage", None)
        if usage is None:
            return
        prompt_tokens = getattr(usage, "prompt_tokens", 0)
        completion_tokens = getattr(usage, "completion_tokens", 0)
        total_tokens = getattr(usage, "total_tokens", prompt_tokens + completion_tokens)
        logger.info(
            "LLM %s: %d prompt + %d completion = %d tokens",
            model,
            prompt_tokens,
            completion_tokens,
            total_tokens,
        )
        try:
            cost = litellm.completion_cost(completion_response=response)
            if cost:
                logger.info("LLM cost: $%.6f", cost)
        except Exception:  # noqa: BLE001
            pass


_gateway: LLMGateway | None = None


def get_gateway() -> LLMGateway:
    """Return a cached LLMGateway instance."""
    global _gateway
    if _gateway is None:
        _gateway = LLMGateway()
    return _gateway
