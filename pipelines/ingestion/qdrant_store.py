from qdrant_client import QdrantClient
from qdrant_client.models import Distance, VectorParams, PointStruct
from typing import List, Dict
import hashlib
import uuid


class QdrantStore:
    """Manage Qdrant collection and upsert chunks."""
    
    def __init__(self, url: str = "http://localhost:6333"):
        self.client = QdrantClient(url=url, check_compatibility=False)
        self.collection_name = "arxiv_papers"
    
    def create_collection(self, vector_size: int = 384):
        """Create collection if it doesn't exist."""
        collections = self.client.get_collections().collections
        collection_names = [c.name for c in collections]
        
        if self.collection_name not in collection_names:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=vector_size,
                    distance=Distance.COSINE
                )
            )
            print(f"Created collection: {self.collection_name}")
    
    def upsert_chunks(self, chunks: List[Dict]) -> int:
        """
        Upsert chunks to Qdrant with deduplication based on content hash.
        
        Returns:
            Number of chunks upserted
        """
        points = []
        
        for chunk in chunks:
            # Generate UUID from content hash
            content_hash = hashlib.sha256(chunk["text"].encode()).hexdigest()
            point_id = uuid.UUID(content_hash[:32])
            
            point = PointStruct(
                id=point_id,
                vector=chunk["embedding"],
                payload={
                    "text": chunk["text"],
                    "paper_id": chunk["metadata"]["paper_id"],
                    "page": chunk["metadata"]["page"],
                    "chunk_index": chunk["metadata"]["chunk_index"],
                }
            )
            points.append(point)
        
        # Upsert in smaller batches
        batch_size = 100
        for i in range(0, len(points), batch_size):
            batch = points[i:i + batch_size]
            self.client.upsert(
                collection_name=self.collection_name,
                points=batch
            )
        
        return len(points)
    
    def get_collection_info(self):
        """Get collection statistics."""
        return self.client.get_collection(self.collection_name)