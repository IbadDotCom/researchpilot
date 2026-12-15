from __future__ import annotations

import functools
import logging
import os
from typing import Any, Callable, TypeVar

from apps.api.config import settings

logger = logging.getLogger(__name__)

F = TypeVar("F", bound=Callable[..., Any])

_langfuse_client = None
_tracing_enabled = False


def _init_langfuse() -> Any:
    global _langfuse_client, _tracing_enabled

    if not settings.enable_tracing:
        return None

    if not settings.langfuse_public_key or not settings.langfuse_secret_key:
        logger.warning("Tracing enabled but Langfuse keys missing — tracing disabled")
        return None

    try:
        from langfuse import Langfuse

        _langfuse_client = Langfuse(
            public_key=settings.langfuse_public_key.get_secret_value(),
            secret_key=settings.langfuse_secret_key.get_secret_value(),
            host=settings.langfuse_host,
        )
        _tracing_enabled = True
        logger.info("Langfuse tracing enabled (%s)", settings.langfuse_host)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Langfuse init failed: %s — tracing disabled", exc)
        _langfuse_client = None

    return _langfuse_client


def get_langfuse() -> Any:
    """Return Langfuse client or None."""
    global _langfuse_client
    if _langfuse_client is None and not _tracing_enabled:
        _init_langfuse()
    return _langfuse_client


def is_tracing_enabled() -> bool:
    return _tracing_enabled


def observe(name: str | None = None, capture_input: bool = True) -> Callable[[F], F]:
    def decorator(func: F) -> F:
        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            client = get_langfuse()
            if client is None:
                return func(*args, **kwargs)

            trace_name = name or func.__name__
            try:
                with client.start_as_current_span(
                    name=trace_name,
                    input={k: v for k, v in kwargs.items() if capture_input},
                ) as span:
                    result = func(*args, **kwargs)
                    try:
                        span.end(output=result)
                    except Exception:  # noqa: BLE001
                        pass
                    return result
            except Exception:  # noqa: BLE001
                return func(*args, **kwargs)

        return wrapper  # type: ignore

    return decorator


def flush() -> None:
    client = get_langfuse()
    if client is not None:
        try:
            client.flush()
        except Exception:  # noqa: BLE001
            pass


def shutdown() -> None:
    client = get_langfuse()
    if client is not None:
        try:
            client.shutdown()
        except Exception:  # noqa: BLE001
            pass
