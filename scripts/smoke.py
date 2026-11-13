"""Smoke test: verify PDF parsing, embeddings, and Qdrant connectivity."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import pdfplumber
from qdrant_client import QdrantClient
from qdrant_client.models import Distance, PointStruct, VectorParams

# Make `apps` importable when running `python scripts/smoke.py` from repo root.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apps.api.config import settings

TEST_COLLECTION = "smoke_test"


def main() -> None:
    print("1. Settings loaded")
    print(f"   app={settings.app_name} env={settings.app_env}")
    print(f"   embedding_model={settings.embedding_model} dim={settings.embedding_dim}")
    print(f"   qdrant={settings.qdrant_url} collection={settings.qdrant_collection}")

    print("2. Checking Qdrant...")
    client = QdrantClient(url=settings.qdrant_url)
    collections = [c.name for c in client.get_collections().collections]
    print(f"   connected; existing collections={collections}")

    print("3. Checking pdfplumber...")
    pdf_path = settings.papers_dir / "2305.14314.pdf"
    if not pdf_path.exists():
        raise FileNotFoundError(f"Missing test PDF: {pdf_path}")

    with pdfplumber.open(pdf_path) as pdf:
        page_count = len(pdf.pages)
        first_page = pdf.pages[0].extract_text() or ""

    print(f"   pages={page_count} first_page_chars={len(first_page)}")
    print(f"   preview={first_page[:120]!r}")

    print("4. Loading embedding model (first run downloads ~130 MB)...")
    # Imported here so the model is only loaded when this script runs.
    from sentence_transformers import SentenceTransformer

    started = time.perf_counter()
    model = SentenceTransformer(settings.embedding_model, device="cpu")
    print(f"   loaded in {time.perf_counter() - started:.1f}s")

    print("5. Embedding test sentences...")
    sentences = [
        "LoRA reduces the number of trainable parameters.",
        "QLoRA combines quantization with low-rank adapters.",
    ]
    started = time.perf_counter()
    vectors = model.encode(sentences, normalize_embeddings=True)
    print(f"   shape={vectors.shape} time={time.perf_counter() - started:.2f}s")

    if vectors.shape[1] != settings.embedding_dim:
        raise ValueError(
            "Embedding dimension mismatch: "
            f"model={vectors.shape[1]} settings={settings.embedding_dim}"
        )

    print("6. Creating temporary Qdrant collection...")
    if client.collection_exists(TEST_COLLECTION):
        client.delete_collection(TEST_COLLECTION)

    client.create_collection(
        collection_name=TEST_COLLECTION,
        vectors_config=VectorParams(
            size=settings.embedding_dim,
            distance=Distance.COSINE,
        ),
    )

    print("7. Upserting and searching...")
    client.upsert(
        collection_name=TEST_COLLECTION,
        points=[
            PointStruct(
                id=index,
                vector=vector.tolist(),
                payload={"text": sentence},
            )
            for index, (sentence, vector) in enumerate(zip(sentences, vectors), start=1)
        ],
    )

    query_vector = model.encode(
        ["What is QLoRA?"],
        normalize_embeddings=True,
    )[0].tolist()

    results = client.query_points(
        collection_name=TEST_COLLECTION,
        query=query_vector,
        limit=2,
        with_payload=True,
    ).points

    for rank, point in enumerate(results, start=1):
        print(f"   {rank}. score={point.score:.4f} text={point.payload['text']!r}")

    print("8. Cleaning up...")
    client.delete_collection(TEST_COLLECTION)
    client.close()

    print("\nSmoke test passed.")


if __name__ == "__main__":
    main()