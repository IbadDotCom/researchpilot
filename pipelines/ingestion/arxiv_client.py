"""arXiv API client: metadata lookup and validated PDF downloads."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from datetime import timezone
from pathlib import Path
from typing import Sequence

import arxiv
import httpx

logger = logging.getLogger(__name__)

DEFAULT_USER_AGENT = "ResearchPilot/0.1"

_ARXIV_ID_RE = re.compile(
    r"(?:arxiv:|https?://arxiv\.org/(?:abs|pdf)/)?"
    r"(?P<id>\d{4}\.\d{4,5})(?:v\d+)?",
    re.IGNORECASE,
)


@dataclass(slots=True)
class PaperMetadata:
    """Metadata for one arXiv paper."""

    arxiv_id: str
    title: str
    authors: list[str] = field(default_factory=list)
    published: str = ""
    updated: str = ""
    primary_category: str = ""
    categories: list[str] = field(default_factory=list)
    abstract: str = ""
    comment: str = ""
    journal_ref: str = ""
    doi: str = ""
    pdf_url: str = ""
    abs_url: str = ""
    pdf_sha256: str = ""
    pdf_path: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def normalize_arxiv_id(value: str) -> str:
    """Return a bare arXiv ID such as ``2305.14314``.

    Accepts ``2305.14314``, ``arXiv:2305.14314v2``, and
    ``https://arxiv.org/abs/2305.14314``.
    """
    value = value.strip()
    match = _ARXIV_ID_RE.search(value)
    if not match:
        raise ValueError(f"Invalid arXiv ID: {value!r}")
    return match.group("id")


class ArxivClient:
    """Fetch paper metadata and download validated PDFs."""

    def __init__(
        self,
        papers_dir: Path,
        *,
        request_delay: float = 3.0,
        timeout: float = 60.0,
        max_retries: int = 3,
        user_agent: str = DEFAULT_USER_AGENT,
    ) -> None:
        self.papers_dir = Path(papers_dir)
        self.papers_dir.mkdir(parents=True, exist_ok=True)
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.user_agent = user_agent

        self._arxiv = arxiv.Client(
            page_size=100,
            delay_seconds=request_delay,
            num_retries=max_retries,
        )
        self._http = httpx.Client(
            follow_redirects=True,
            timeout=timeout,
            headers={"User-Agent": user_agent},
        )

    # ------------------------------------------------------------------
    # Context manager
    # ------------------------------------------------------------------
    def __enter__(self) -> "ArxivClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._http.close()

    # ------------------------------------------------------------------
    # Metadata
    # ------------------------------------------------------------------
    def fetch_metadata(
        self,
        arxiv_ids: Sequence[str],
        *,
        batch_size: int = 50,
    ) -> dict[str, PaperMetadata]:
        """Fetch metadata for a batch of arXiv IDs.

        Invalid or missing IDs are logged and skipped.
        """
        normalized: list[str] = []
        for raw in arxiv_ids:
            try:
                normalized.append(normalize_arxiv_id(raw))
            except ValueError as exc:
                logger.warning("Skipping invalid ID %r: %s", raw, exc)

        normalized = list(dict.fromkeys(normalized))
        if not normalized:
            return {}

        results: dict[str, PaperMetadata] = {}

        for start in range(0, len(normalized), batch_size):
            batch = normalized[start : start + batch_size]
            try:
                results.update(self._fetch_batch(batch))
            except Exception as exc:  # noqa: BLE001 - one bad batch must not stop the run
                logger.warning("Batch failed (%s); retrying one by one", exc)
                for arxiv_id in batch:
                    try:
                        results.update(self._fetch_batch([arxiv_id]))
                    except Exception as inner:  # noqa: BLE001
                        logger.error("Metadata failed for %s: %s", arxiv_id, inner)

        missing = sorted(set(normalized) - set(results))
        if missing:
            logger.warning(
                "No metadata returned for %d IDs (first 20: %s)",
                len(missing),
                missing[:20],
            )

        return results

    def _fetch_batch(self, arxiv_ids: list[str]) -> dict[str, PaperMetadata]:
        search = arxiv.Search(id_list=arxiv_ids)
        found: dict[str, PaperMetadata] = {}

        for result in self._arxiv.results(search):
            arxiv_id = normalize_arxiv_id(result.entry_id)
            found[arxiv_id] = self._to_metadata(result)

        return found

    @staticmethod
    def _to_metadata(result: arxiv.Result) -> PaperMetadata:
        arxiv_id = normalize_arxiv_id(result.entry_id)
        return PaperMetadata(
            arxiv_id=arxiv_id,
            title=" ".join(result.title.split()),
            authors=[author.name for author in result.authors],
            published=result.published.astimezone(timezone.utc).isoformat(),
            updated=result.updated.astimezone(timezone.utc).isoformat(),
            primary_category=result.primary_category,
            categories=list(result.categories),
            abstract=" ".join(result.summary.split()),
            comment=" ".join((result.comment or "").split()),
            journal_ref=(result.journal_ref or "").strip(),
            doi=(result.doi or "").strip(),
            pdf_url=result.pdf_url or "",
            abs_url=f"https://arxiv.org/abs/{arxiv_id}",
        )

    # ------------------------------------------------------------------
    # PDF download
    # ------------------------------------------------------------------
    def download_pdf(self, metadata: PaperMetadata) -> PaperMetadata:
        """Download a paper PDF if needed and attach its path and SHA-256."""
        target = self.papers_dir / f"{metadata.arxiv_id}.pdf"
        partial = target.with_suffix(".pdf.part")

        if target.exists() and self._is_valid_pdf(target):
            metadata.pdf_path = str(target)
            metadata.pdf_sha256 = self._sha256(target)
            logger.info("PDF already present: %s", target.name)
            self._write_metadata(metadata)
            return metadata

        if not metadata.pdf_url:
            raise ValueError(f"No PDF URL for {metadata.arxiv_id}")

        logger.info("Downloading %s", metadata.pdf_url)
        last_error: Exception | None = None

        for attempt in range(1, self.max_retries + 1):
            try:
                response = self._http.get(metadata.pdf_url)
                response.raise_for_status()
                self._validate_response(response)

                partial.write_bytes(response.content)
                if not self._is_valid_pdf(partial):
                    raise ValueError("Downloaded file is not a valid PDF")

                partial.replace(target)
                metadata.pdf_path = str(target)
                metadata.pdf_sha256 = self._sha256(target)
                self._write_metadata(metadata)

                logger.info(
                    "Saved %s (%.1f KB)",
                    target.name,
                    target.stat().st_size / 1024,
                )
                time.sleep(self.request_delay)
                return metadata
            except Exception as exc:  # noqa: BLE001 - retry boundary
                last_error = exc
                partial.unlink(missing_ok=True)
                logger.warning(
                    "Download attempt %d/%d failed for %s: %s",
                    attempt,
                    self.max_retries,
                    metadata.arxiv_id,
                    exc,
                )
                if attempt < self.max_retries:
                    time.sleep(2 ** attempt)

        raise RuntimeError(
            f"Failed to download {metadata.arxiv_id} "
            f"after {self.max_retries} attempts"
        ) from last_error

    @staticmethod
    def _validate_response(response: httpx.Response) -> None:
        content_type = response.headers.get("content-type", "").lower()
        looks_like_pdf = response.content.startswith(b"%PDF-")
        if "application/pdf" not in content_type and not looks_like_pdf:
            raise ValueError(f"Unexpected content type: {content_type!r}")
        if len(response.content) < 10_000:
            raise ValueError("Downloaded file is too small to be a paper PDF")

    @staticmethod
    def _is_valid_pdf(path: Path) -> bool:
        try:
            with path.open("rb") as handle:
                return handle.read(5) == b"%PDF-"
        except OSError:
            return False

    @staticmethod
    def _sha256(path: Path) -> str:
        digest = hashlib.sha256()
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1024 * 1024), b""):
                digest.update(block)
        return digest.hexdigest()

    def _write_metadata(self, metadata: PaperMetadata) -> None:
        path = self.papers_dir / f"{metadata.arxiv_id}.json"
        path.write_text(
            json.dumps(metadata.to_dict(), indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
