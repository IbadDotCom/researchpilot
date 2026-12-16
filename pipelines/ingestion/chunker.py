"""Token-based, section-aware chunking."""

from __future__ import annotations

import hashlib
from collections.abc import Iterator
from typing import Any

import tiktoken


class TextChunker:
    """Split parsed papers into overlapping token windows."""

    def __init__(
        self,
        chunk_size: int = 400,
        chunk_overlap: int = 50,
        *,
        encoding_name: str = "cl100k_base",
        min_chunk_tokens: int = 25,
        min_alpha_ratio: float = 0.45,
    ) -> None:
        if chunk_size <= 0:
            raise ValueError("chunk_size must be positive")
        if not 0 <= chunk_overlap < chunk_size:
            raise ValueError("chunk_overlap must be >= 0 and < chunk_size")
        if min_chunk_tokens <= 0:
            raise ValueError("min_chunk_tokens must be positive")

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.min_chunk_tokens = min_chunk_tokens
        self.min_alpha_ratio = min_alpha_ratio
        self._encoding = tiktoken.get_encoding(encoding_name)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def chunk(self, parsed_doc: dict[str, Any]) -> list[dict[str, Any]]:
        paper_id = parsed_doc.get("paper_id", "")
        sections = self._sections_from_document(parsed_doc)
        chunks: list[dict[str, Any]] = []
        chunk_index = 0

        for section in sections:
            body = (section.get("text") or "").strip()
            if not body:
                continue

            header = (
                section.get("section_path")
                or section.get("heading")
                or ""
            ).strip()
            tokens = self._encoding.encode(body)

            for window in self._windows(tokens):
                text_body = self._encoding.decode(window).strip()
                if not text_body:
                    continue

                text = f"{header}\n{text_body}".strip() if header else text_body
                token_count = self.count_tokens(text)

                if token_count < self.min_chunk_tokens:
                    continue
                if self._alpha_ratio(text_body) < self.min_alpha_ratio:
                    continue

                chunk_index += 1
                chunks.append(
                    {
                        "text": text,
                        "metadata": {
                            "paper_id": paper_id,
                            "title": parsed_doc.get("title", ""),
                            "authors": parsed_doc.get("authors", []),
                            "year": parsed_doc.get("year", ""),
                            "section": section.get("heading", ""),
                            "section_path": section.get("section_path", ""),
                            "page": section.get("page_start", 0),
                            "page_start": section.get("page_start", 0),
                            "page_end": section.get("page_end", 0),
                            "chunk_index": chunk_index,
                            "chunk_hash": hashlib.sha256(
                                text.encode("utf-8")
                            ).hexdigest(),
                            "token_count": token_count,
                            "char_count": len(text),
                        },
                    }
                )

        return chunks

    def count_tokens(self, text: str) -> int:
        return len(self._encoding.encode(text))

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------
    def _windows(self, tokens: list[int]) -> Iterator[list[int]]:
        if len(tokens) <= self.chunk_size:
            yield tokens
            return

        start = 0
        while start < len(tokens):
            end = min(start + self.chunk_size, len(tokens))
            yield tokens[start:end]
            if end == len(tokens):
                break
            start = end - self.chunk_overlap

    @staticmethod
    def _sections_from_document(parsed_doc: dict[str, Any]) -> list[dict[str, Any]]:
        sections = [
            section
            for section in (parsed_doc.get("sections") or [])
            if (section.get("text") or "").strip()
        ]
        if sections:
            return sections

        return [
            {
                "heading": f"Page {page.get('page_num', 0)}",
                "section_path": f"Page {page.get('page_num', 0)}",
                "text": page.get("text", ""),
                "page_start": page.get("page_num", 0),
                "page_end": page.get("page_num", 0),
            }
            for page in parsed_doc.get("pages", [])
        ]

    @staticmethod
    def _alpha_ratio(text: str) -> float:
        visible = [char for char in text if not char.isspace()]
        if not visible:
            return 0.0
        return sum(char.isalpha() for char in visible) / len(visible)

