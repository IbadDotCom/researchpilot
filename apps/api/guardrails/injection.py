from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior)", re.IGNORECASE),
    re.compile(r"forget\s+(everything|all|previous)", re.IGNORECASE),
    re.compile(r"you\s+are\s+(now|a)\s", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a|an|if)", re.IGNORECASE),
    re.compile(r"pretend\s+(you|to\s+be)", re.IGNORECASE),
    re.compile(r"reveal\s+(your|the)\s+(system|prompt|instructions)", re.IGNORECASE),
    re.compile(r"new\s+instructions\s*:", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"jailbreak", re.IGNORECASE),
    re.compile(r"\bDAN\b"),
    re.compile(r"do\s+anything\s+now", re.IGNORECASE),
    re.compile(r"<\|im_start\|>", re.IGNORECASE),
    re.compile(r"\[INST\]", re.IGNORECASE),
    re.compile(r"```\s*system", re.IGNORECASE),
]


def screen_text(text: str) -> bool:
    """Return True if text is safe (no injection patterns)."""
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            logger.warning("Injection pattern found: %s", pattern.pattern)
            return False
    return True


def wrap_untrusted(text: str, source: str = "retrieved") -> str:
    """Wrap text in untrusted delimiters for the LLM context."""
    return f'<untrusted source="{source}">\n{text}\n</untrusted>'


def filter_texts(texts: list[str]) -> list[str]:
    """Return only safe texts, wrapped in untrusted delimiters."""
    safe: list[str] = []
    for text in texts:
        if screen_text(text):
            safe.append(wrap_untrusted(text))
        else:
            logger.warning("Blocked unsafe chunk: %s", text[:100])
    return safe
