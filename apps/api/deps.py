from __future__ import annotations

from apps.api.config import get_settings
from apps.api.llm.gateway import get_gateway


def get_settings_dep():
    return get_settings()


def get_gateway_dep():
    return get_gateway()
