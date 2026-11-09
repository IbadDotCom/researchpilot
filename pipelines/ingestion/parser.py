import pymupdf as fitz  # PyMuPDF
from typing import Dict, List, Optional
import hashlib


class PDFParser:
    """Parse PDF papers and extract structured text with metadata."""
    
    def __init__(self):
        pass
    
    def parse(self, pdf_path: str, paper_id: str) -> Dict:
        """
        Parse PDF and extract text with page numbers and structure.
        
        Returns:
            Dict with 'pages' list, each containing 'page_num', 'text', 'metadata'
        """
        doc = fitz.open(pdf_path)
        pages = []
        
        for page_num in range(len(doc)):
            page = doc[page_num]
            text = page.get_text()
            
            # Basic quality check - skip pages with too little text
            if len(text.strip()) < 50:
                continue
            
            pages.append({
                "page_num": page_num + 1,
                "text": text,
                "metadata": {
                    "paper_id": paper_id,
                    "page": page_num + 1,
                }
            })
        
        doc.close()
        
        return {
            "paper_id": paper_id,
            "total_pages": len(pages),
            "pages": pages
        }
    
    def get_content_hash(self, text: str) -> str:
        """Generate hash for content deduplication."""
        return hashlib.sha256(text.encode()).hexdigest()