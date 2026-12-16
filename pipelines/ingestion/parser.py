"""PDF parsing with pdfplumber: column-aware text and section structure."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any, cast

import pdfplumber

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"[ \t]+")
_PAGE_NUMBER_RE = re.compile(r"^\s*\d{1,4}\s*$")
_ARXIV_HEADER_RE = re.compile(
    r"^\s*arXiv:\d{4}\.\d{4,5}v\d+\s+.*$",
    re.IGNORECASE,
)
_NUMBERED_HEADING_RE = re.compile(
    r"^(\d+(?:\.\d+)*)\.?\s+([A-Z][^\n]{2,80})$"
)

_KNOWN_HEADINGS = {
    "abstract",
    "introduction",
    "related work",
    "background",
    "method",
    "methods",
    "approach",
    "experiments",
    "experimental setup",
    "results",
    "discussion",
    "conclusion",
    "conclusions",
    "references",
    "bibliography",
    "appendix",
    "limitations",
}


class PaperParser:
    """Parse arXiv PDFs into pages and sections with page spans."""

    def __init__(
        self,
        *,
        include_references: bool = False,
        min_page_words: int = 20,
    ) -> None:
        self.include_references = include_references
        self.min_page_words = min_page_words

    def parse(
        self,
        pdf_path: str | Path,
        paper_id: str,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        path = Path(pdf_path)
        if not path.exists():
            raise FileNotFoundError(f"PDF not found: {path}")

        meta = metadata if metadata is not None else self._load_sidecar(path)

        pages: list[dict[str, Any]] = []
        with pdfplumber.open(path) as pdf:
            total_pages = len(pdf.pages)
            for index, page in enumerate(pdf.pages, start=1):
                try:
                    text, is_two_column = self._extract_page_text(page)
                except Exception as exc:  # noqa: BLE001 - one bad page must not stop parsing
                    logger.warning("Page %d failed: %s", index, exc)
                    continue

                word_count, alpha_ratio, quality = self._quality(text)
                if word_count < self.min_page_words:
                    continue

                pages.append(
                    {
                        "page_num": index,
                        "text": text,
                        "is_two_column": is_two_column,
                        "word_count": word_count,
                        "alpha_ratio": round(alpha_ratio, 3),
                        "quality": round(quality, 3),
                        "metadata": {"paper_id": paper_id, "page": index},
                    }
                )

        sections = self._build_sections(
            [(page["page_num"], page["text"]) for page in pages]
        )

        return {
            "paper_id": paper_id,
            "title": meta.get("title", ""),
            "authors": meta.get("authors", []),
            "year": str(meta.get("published", ""))[:4],
            "total_pages": total_pages,
            "kept_pages": len(pages),
            "pages": pages,
            "sections": sections,
        }

    # ------------------------------------------------------------------
    # Page extraction
    # ------------------------------------------------------------------
    def _extract_page_text(self, page: pdfplumber.page.Page) -> tuple[str, bool]:
        words = page.extract_words(
            extra_attrs=["size", "fontname"],
            keep_blank_chars=False,
        )
        if not words:
            return "", False

        mid = page.width / 2
        left = sum(1 for word in words if word["x1"] <= mid - 5)
        right = sum(1 for word in words if word["x0"] >= mid + 5)
        spanning = len(words) - left - right

        is_two_column = (
            len(words) >= 40
            and left / len(words) >= 0.2
            and right / len(words) >= 0.2
            and spanning / len(words) <= 0.15
        )

        if not is_two_column:
            return self._clean_text(page.extract_text() or ""), False

        left_text = page.crop((0, 0, mid, page.height)).extract_text() or ""
        right_text = page.crop((mid, 0, page.width, page.height)).extract_text() or ""
        return self._clean_text(f"{left_text}\n\n{right_text}"), True

    def _clean_text(self, text: str) -> str:
        lines: list[str] = []
        for raw_line in text.splitlines():
            line = _WHITESPACE_RE.sub(" ", raw_line.strip())
            if not line:
                lines.append("")
                continue
            if _PAGE_NUMBER_RE.match(line):
                continue
            if _ARXIV_HEADER_RE.match(line):
                continue
            lines.append(line)

        cleaned = "\n".join(lines)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
        return cleaned.strip()

    @staticmethod
    def _quality(text: str) -> tuple[int, float, float]:
        words = text.split()
        word_count = len(words)
        visible = [char for char in text if not char.isspace()]
        alpha_ratio = (
            sum(char.isalpha() for char in visible) / len(visible)
            if visible
            else 0.0
        )
        quality = min(1.0, word_count / 120.0) * min(1.0, alpha_ratio / 0.6)
        return word_count, alpha_ratio, quality

    # ------------------------------------------------------------------
    # Section structure
    # ------------------------------------------------------------------
    def _build_sections(
        self,
        page_texts: list[tuple[int, str]],
    ) -> list[dict[str, Any]]:
        sections: list[dict[str, Any]] = []
        current: dict[str, Any] | None = None
        stack: list[tuple[int, str]] = []
        stop = False

        for page_num, text in page_texts:
            if stop:
                break
            for raw_line in text.splitlines():
                line = raw_line.strip()
                if not line:
                    if current is not None:
                        current["text"] += "\n"
                    continue

                heading = self._detect_heading(line)
                if heading is not None:
                    level, title = heading

                    if not self.include_references and self._is_references(title):
                        stop = True
                        break

                    while stack and stack[-1][0] >= level:
                        stack.pop()
                    stack.append((level, title))

                    current = {
                        "heading": title,
                        "level": level,
                        "section_path": " > ".join(item[1] for item in stack),
                        "text": "",
                        "page_start": page_num,
                        "page_end": page_num,
                    }
                    sections.append(current)
                    continue

                if current is None:
                    continue

                current["text"] += line + "\n"
                current["page_end"] = page_num

        for section in sections:
            section["text"] = section["text"].strip()

        sections = [section for section in sections if section["text"]]

        if not sections:
            for page_num, text in page_texts:
                sections.append(
                    {
                        "heading": f"Page {page_num}",
                        "level": 1,
                        "section_path": f"Page {page_num}",
                        "text": text,
                        "page_start": page_num,
                        "page_end": page_num,
                    }
                )

        return sections

    def _detect_heading(self, line: str) -> tuple[int, str] | None:
        if not 3 <= len(line) <= 100:
            return None

        match = _NUMBERED_HEADING_RE.match(line)
        if match:
            number = match.group(1)
            return number.count(".") + 1, line

        normalized = line.lower().strip(" .:")
        if normalized in _KNOWN_HEADINGS:
            return 1, line

        if (
            line.isupper()
            and 4 <= len(line) <= 60
            and any(char.isalpha() for char in line)
        ):
            return 1, line

        return None

    @staticmethod
    def _is_references(title: str) -> bool:
        normalized = title.lower().strip(" .:")
        return normalized in {"references", "bibliography"} or normalized.startswith(
            "references"
        )

    @staticmethod
    def _load_sidecar(pdf_path: Path) -> dict[str, Any]:
        sidecar = pdf_path.with_suffix(".json")
        if not sidecar.exists():
            return {}
        try:
            return cast(dict[str, Any], json.loads(sidecar.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Could not read metadata sidecar %s: %s", sidecar, exc)
            return {}

            