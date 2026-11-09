from typing import List, Dict
import re


class TextChunker:
    """Split text into chunks with overlap, respecting section boundaries."""
    
    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
    
    def chunk(self, parsed_doc: Dict) -> List[Dict]:
        """
        Split parsed document into chunks.
        
        Returns:
            List of chunks with text, metadata, and hash
        """
        chunks = []
        
        for page in parsed_doc["pages"]:
            text = page["text"]
            page_num = page["page_num"]
            paper_id = parsed_doc["paper_id"]
            
            # Split into chunks with overlap
            page_chunks = self._split_text(text)
            
            for i, chunk_text in enumerate(page_chunks):
                chunk = {
                    "text": chunk_text,
                    "metadata": {
                        "paper_id": paper_id,
                        "page": page_num,
                        "chunk_index": i,
                    }
                }
                chunks.append(chunk)
        
        return chunks
    
    def _split_text(self, text: str) -> List[str]:
        """Split text into overlapping chunks."""
        chunks = []
        start = 0
        
        while start < len(text):
            end = start + self.chunk_size
            chunk = text[start:end]
            
            # Try to break at sentence boundary
            if end < len(text):
                last_period = chunk.rfind(".")
                if last_period > self.chunk_size * 0.7:
                    chunk = chunk[:last_period + 1]
            
            chunks.append(chunk.strip())
            
            # Move start with overlap, ensure it always advances
            advance = max(len(chunk) - self.chunk_overlap, 1)
            start = start + advance
            
            # Safety check to prevent infinite loops
            if len(chunks) > 1000:
                break
        
        return chunks