from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)

MAX_INPUT_LENGTH = 2000

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"disregard\s+(all\s+)?(previous|above|prior)", re.IGNORECASE),
    re.compile(r"forget\s+(everything|all|previous)", re.IGNORECASE),
    re.compile(r"you\s+are\s+(now|a)\s", re.IGNORECASE),
    re.compile(r"act\s+as\s+(a|an|if)", re.IGNORECASE),
    re.compile(r"pretend\s+(you|to\s+be)", re.IGNORECASE),
    re.compile(r"reveal\s+(your|the)\s+(system|prompt|instructions)", re.IGNORECASE),
    re.compile(r"print\s+(your|the)\s+(prompt|instructions|system)", re.IGNORECASE),
    re.compile(r"override\s+(previous|system|all)\s+instructions", re.IGNORECASE),
    re.compile(r"new\s+instructions\s*:", re.IGNORECASE),
    re.compile(r"system\s*:\s*", re.IGNORECASE),
    re.compile(r"jailbreak", re.IGNORECASE),
    re.compile(r"\bDAN\b"),
    re.compile(r"do\s+anything\s+now", re.IGNORECASE),
    re.compile(r"<\|im_start\|>", re.IGNORECASE),
    re.compile(r"\[INST\]", re.IGNORECASE),
    re.compile(r"```\s*system", re.IGNORECASE),
]

_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[EMAIL]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[SSN]"),
    (re.compile(r"\b(?:\d{4}[-\s]?){3}\d{4}\b"), "[CARD]"),
    (re.compile(r"\b(\+?\d{1,3}[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "[PHONE]"),
]


@dataclass
class InputCheckResult:
    passed: bool
    sanitized: str
    blocked_reason: str | None = None
    pii_found: list[str] = field(default_factory=list)


def check_input(text: str) -> InputCheckResult:
    """Validate and sanitize user input."""
    if not text or not text.strip():
        return InputCheckResult(passed=False, sanitized="", blocked_reason="empty input")

    if len(text) > MAX_INPUT_LENGTH:
        return InputCheckResult(
            passed=False, sanitized="", blocked_reason="input too long"
        )

    if "\x00" in text:
        return InputCheckResult(
            passed=False, sanitized="", blocked_reason="null bytes detected"
        )

    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return InputCheckResult(
                passed=False, sanitized="", blocked_reason="prompt injection detected"
            )

    sanitized = text
    pii_found: list[str] = []
    for pattern, replacement in _PII_PATTERNS:
        if pattern.search(sanitized):
            pii_found.append(replacement.strip("[]"))
            sanitized = pattern.sub(replacement, sanitized)

    return InputCheckResult(
        passed=True, sanitized=sanitized, pii_found=pii_found
    )
