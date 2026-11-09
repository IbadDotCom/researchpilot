from sentence_transformers import SentenceTransformer
from typing import List, Dict
import numpy as np


class Embedder:
    """Generate embeddings for text chunks using sentence-transformers."""
    
    def __init__(self, model_name: str = "sentence-transformers/all-MiniLM-L6-v2"):
        self.model = SentenceTransformer(model_name)
        self.model_name = model_name
    
    def embed(self, chunks: List[Dict]) -> List[Dict]:
        """
        Generate embeddings for chunks.
        
        Returns:
            Chunks with added 'embedding' field
        """
        texts = [chunk["text"] for chunk in chunks]
        
        # Batch embedding
        embeddings = self.model.encode(
            texts,
            batch_size=32,
            show_progress_bar=True,
            normalize_embeddings=True
        )
        
        # Add embeddings to chunks
        for chunk, embedding in zip(chunks, embeddings):
            chunk["embedding"] = embedding.tolist()
        
        return chunks

