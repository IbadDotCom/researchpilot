from __future__ import annotations

import argparse
import logging
import sys
from collections import Counter
from pathlib import Path

from pipelines.ingestion.arxiv_client import normalize_arxiv_id
from pipelines.ingestion.pipeline import IngestionPipeline

logger = logging.getLogger(__name__)


def _read_ids_from_file(path: Path) -> list[str]:
    """Read arXiv IDs from a text file (one per line, commas allowed)."""
    ids: list[str] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for part in line.replace(",", " ").split():
            if part:
                ids.append(part)
    return ids


def _ids_from_query(query: str, limit: int) -> list[str]:
    """Fetch paper IDs from an arXiv search query."""
    import arxiv

    client = arxiv.Client(delay_seconds=3.0, num_retries=3)
    search = arxiv.Search(query=query, max_results=limit)
    ids: list[str] = []

    for result in client.results(search):
        try:
            ids.append(normalize_arxiv_id(result.entry_id))
        except ValueError:
            continue

    return ids


def _normalize_many(raw_ids: list[str]) -> list[str]:
    normalized: list[str] = []
    for raw in raw_ids:
        try:
            normalized.append(normalize_arxiv_id(raw))
        except ValueError:
            logger.warning("Skipping invalid ID: %s", raw)

    return list(dict.fromkeys(normalized))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="researchpilot-ingest",
        description="Ingest arXiv papers into ResearchPilot.",
    )

    source = parser.add_mutually_exclusive_group()
    source.add_argument(
        "--ids",
        nargs="+",
        metavar="ID",
        help="arXiv IDs or URLs (space-separated)",
    )
    source.add_argument(
        "--file",
        type=Path,
        metavar="PATH",
        help="File with one ID per line (commas allowed)",
    )
    source.add_argument(
        "--query",
        metavar="TEXT",
        help="arXiv search query (fetches paper IDs)",
    )

    parser.add_argument(
        "--limit",
        type=int,
        default=100,
        help="Max papers to ingest (default: 100)",
    )
    parser.add_argument(
        "--resume",
        action="store_true",
        default=True,
        help="Skip already ingested papers (default)",
    )
    parser.add_argument(
        "--no-resume",
        dest="resume",
        action="store_false",
        help="Re-ingest even done papers",
    )
    parser.add_argument(
        "--reindex",
        action="store_true",
        help="Force re-ingest all selected papers",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="List IDs only, do not ingest",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level",
    )

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    raw_ids: list[str] = []
    if args.ids:
        raw_ids.extend(args.ids)
    if args.file:
        if not args.file.exists():
            logger.error("File not found: %s", args.file)
            return 2
        raw_ids.extend(_read_ids_from_file(args.file))
    if args.query:
        logger.info("Searching arXiv for %r", args.query)
        raw_ids.extend(_ids_from_query(args.query, args.limit))

    ids = _normalize_many(raw_ids)
    if args.limit and args.limit > 0:
        ids = ids[: args.limit]

    if not ids:
        logger.error("No valid arXiv IDs to ingest.")
        return 2

    logger.info("Selected %d paper(s)", len(ids))
    for arxiv_id in ids:
        print(arxiv_id)

    if args.dry_run:
        return 0

    force = args.reindex
    skip_done = args.resume and not args.reindex

    with IngestionPipeline() as pipeline:
        results = pipeline.ingest_many(ids, skip_done=skip_done, force=force)

    counts = Counter(result["status"] for result in results)
    print("\nSummary:", dict(counts))

    failed = [
        (result["arxiv_id"], result.get("error"))
        for result in results
        if result["status"] == "failed"
    ]
    if failed:
        print("\nFailed papers:")
        for arxiv_id, error in failed:
            print(f"  - {arxiv_id}: {error}")
        return 1

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

