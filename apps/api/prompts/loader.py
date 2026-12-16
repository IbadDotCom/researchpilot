from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, cast

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parent
_DEFAULT_VERSION = "v1"

_PLACEHOLDER_RE = re.compile(r"\{\{\s*(\w+)\s*\}\}")


class PromptLoader:
    """Load and render versioned prompt templates."""

    def __init__(
        self,
        version: str = _DEFAULT_VERSION,
        base_dir: Path | None = None,
    ) -> None:
        self.version = version
        self.base_dir = (base_dir or _BASE_DIR) / version
        self.manifest = self._load_manifest()

    def _load_manifest(self) -> dict[str, Any]:
        manifest_path = self.base_dir.parent / "manifest.json"
        if manifest_path.exists():
            try:
                return cast(dict[str, Any], json.loads(manifest_path.read_text(encoding="utf-8")))
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Could not read manifest: %s", exc)
        return {"version": self.version, "prompts": {}}

    def list_prompts(self) -> list[str]:
        """Return sorted list of prompt names (without .md)."""
        if not self.base_dir.exists():
            return []
        return sorted(p.stem for p in self.base_dir.glob("*.md"))

    def load(self, name: str) -> str:
        path = self.base_dir / f"{name}.md"
        if not path.exists():
            raise FileNotFoundError(f"Prompt not found: {path}")
        content = path.read_text(encoding="utf-8").strip()
        return cast(str, content)

    def render(self, name: str, **variables: Any) -> str:
        """Load a prompt and replace {{variable}} placeholders."""
        template = self.load(name)

        def replacer(match: re.Match[str]) -> str:
            key = match.group(1)
            if key in variables:
                return str(variables[key])
            return match.group(0)

        return _PLACEHOLDER_RE.sub(replacer, template)

    def hash(self, name: str) -> str:
        """SHA-256 of the prompt file content."""
        return hashlib.sha256(self.load(name).encode("utf-8")).hexdigest()

    def info(self, name: str) -> dict[str, Any]:
        """Metadata for a prompt."""
        entry = self.manifest.get("prompts", {}).get(name, {})
        return {
            "name": name,
            "version": self.version,
            "description": entry.get("description", ""),
            "hash": self.hash(name),
        }


_loader: PromptLoader | None = None


def get_prompt_loader(version: str = _DEFAULT_VERSION) -> PromptLoader:
    """Return a cached PromptLoader instance."""
    global _loader
    if _loader is None or _loader.version != version:
        _loader = PromptLoader(version=version)
    return _loader

