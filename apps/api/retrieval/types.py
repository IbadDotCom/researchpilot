from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RetrievedChunk:
    text: str
    score: float
    paper_id: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: int = 0
    section: str = ""
    section_path: str = ""
    page_start: int = 0
    page_end: int = 0
    chunk_index: int = 0
    chunk_hash: str = ""
    token_count: int = 0
    qdrant_id: str = ""

    def citation(self) -> str:
        return f"{self.paper_id} p{self.page_start}"

