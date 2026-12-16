from pathlib import Path

import arxiv
import requests

from .chunker import TextChunker
from .embedder import Embedder
from .parser import PaperParser
from .qdrant_store import QdrantStore


def download_paper(arxiv_id: str, download_dir: str = "data/papers") -> str:
    """Download paper from arXiv by ID."""
    client = arxiv.Client()
    search = arxiv.Search(id_list=[arxiv_id])
    paper = next(client.results(search))
    
    download_path = Path(download_dir)
    download_path.mkdir(parents=True, exist_ok=True)
    
    pdf_path = download_path / f"{arxiv_id}.pdf"
    
    # Download using the PDF URL
    response = requests.get(paper.pdf_url)
    with open(pdf_path, 'wb') as f:
        f.write(response.content)
    
    return str(pdf_path)


def ingest_paper(arxiv_id: str):
    """Full ingestion pipeline for a single paper."""
    print(f"Processing paper: {arxiv_id}")
    
    # Step 1: Download
    print("Downloading PDF...")
    pdf_path = download_paper(arxiv_id)
    
    # Step 2: Parse
    print("Parsing PDF...")
    parser = PaperParser()
    parsed = parser.parse(pdf_path, arxiv_id)
    
    # Step 3: Chunk
    print("Chunking text...")
    chunker = TextChunker(chunk_size=500, chunk_overlap=50)
    chunks = chunker.chunk(parsed)
    print(f"Created {len(chunks)} chunks")
    
    # Step 4: Embed
    print("Generating embeddings...")
    embedder = Embedder()
    chunks = embedder.embed(chunks)
    
    # Step 5: Upsert to Qdrant
    print("Upserting to Qdrant...")
    store = QdrantStore()
    store.create_collection(vector_size=384)
    upserted = store.upsert_chunks(chunks)
    print(f"Upserted {upserted} chunks")
    
    # Print collection info
    info = store.get_collection_info()
    print(f"Collection now has {info.points_count} points")


if __name__ == "__main__":
    # Test with a sample paper
    sample_paper = "2305.14314"  # Llama 2 paper
    ingest_paper(sample_paper)

