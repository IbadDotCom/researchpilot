from __future__ import annotations

from pydantic import BaseModel, Field, field_validator


class Citation(BaseModel):
    chunk_id: str | None = None
    paper_id: str
    section: str = ""
    page: int = 0
    quote: str = ""

    @field_validator("paper_id", mode="before")
    @classmethod
    def _coerce_paper_id(cls, value: object) -> str:
        if value is None:
            return ""
        return str(value)

    @field_validator("page", mode="before")
    @classmethod
    def _coerce_page(cls, value: object) -> int:
        if value is None:
            return 0
        try:
            return int(str(value))
        except (TypeError, ValueError):
            return 0


class Claim(BaseModel):
    text: str
    citation_ids: list[str] = Field(default_factory=list)

    @field_validator("citation_ids", mode="before")
    @classmethod
    def _coerce_citation_ids(cls, value: object) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list):
            value = [value]
        return [str(item) for item in value]


class Answer(BaseModel):
    claims: list[Claim] = Field(default_factory=list)
    citations: list[Citation] = Field(default_factory=list)
    confidence: float = 0.0
    refusal_reason: str | None = None

    @field_validator("confidence", mode="before")
    @classmethod
    def _coerce_confidence(cls, value: object) -> float:
        if value is None:
            return 0.0
        try:
            return float(str(value))
        except (TypeError, ValueError):
            return 0.0

    @field_validator("refusal_reason", mode="before")
    @classmethod
    def _coerce_refusal(cls, value: object) -> str | None:
        if value is None or value is False:
            return None
        if isinstance(value, str) and value.strip().lower() in ("", "null", "none"):
            return None
        return str(value)


class RewriteResult(BaseModel):
    standalone_query: str


class VerificationResult(BaseModel):
    supported: bool
    unsupported_claims: list[str] = Field(default_factory=list)
    repaired_answer: Answer | None = None

    @field_validator("supported", mode="before")
    @classmethod
    def _coerce_supported(cls, value: object) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in ("true", "1", "yes")
        return bool(value)


class CompareRow(BaseModel):
    aspect: str
    paper_a: str
    paper_b: str


class CompareTable(BaseModel):
    aspects: list[str] = Field(default_factory=list)
    rows: list[CompareRow] = Field(default_factory=list)

