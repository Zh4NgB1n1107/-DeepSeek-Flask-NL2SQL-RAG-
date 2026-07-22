import os
import re
import json
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime

from loguru import logger


@dataclass
class Document:
    doc_id: str
    content: str
    metadata: Dict[str, Any]
    source: str
    chunk_index: int = 0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())


@dataclass
class SearchResult:
    doc: Document
    score: float
    highlight: str


class DocumentProcessor:
    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
    
    def process_pdf(self, pdf_path: str) -> List[Document]:
        documents = []
        try:
            import fitz
            doc = fitz.open(pdf_path)
            full_text = ""
            for page_num, page in enumerate(doc):
                text = page.get_text()
                full_text += text + "\n"
            doc.close()
            
            chunks = self._split_text(full_text)
            
            filename = Path(pdf_path).name
            metadata = self._extract_metadata(filename, full_text)
            
            for i, chunk in enumerate(chunks):
                doc = Document(
                    doc_id=f"{filename}_{i}",
                    content=chunk,
                    metadata=metadata,
                    source=pdf_path,
                    chunk_index=i
                )
                documents.append(doc)
            
            logger.info(f"处理PDF {filename}: {len(documents)} 个文档块")
            
        except Exception as e:
            logger.error(f"处理PDF失败 {pdf_path}: {e}")
        
        return documents
    
    def process_text(self, text: str, source: str, metadata: Dict = None) -> List[Document]:
        chunks = self._split_text(text)
        documents = []
        
        for i, chunk in enumerate(chunks):
            doc = Document(
                doc_id=f"{source}_{i}",
                content=chunk,
                metadata=metadata or {},
                source=source,
                chunk_index=i
            )
            documents.append(doc)
        
        return documents
    
    def _split_text(self, text: str) -> List[str]:
        text = re.sub(r'\s+', ' ', text)
        text = re.sub(r'\n+', '\n', text)
        
        sentences = re.split(r'[。！？\n]', text)
        
        chunks = []
        current_chunk = ""
        
        for sentence in sentences:
            sentence = sentence.strip()
            if not sentence:
                continue
            
            if len(current_chunk) + len(sentence) <= self.chunk_size:
                current_chunk += sentence + "。"
            else:
                if current_chunk:
                    chunks.append(current_chunk.strip())
                current_chunk = sentence + "。"
        
        if current_chunk:
            chunks.append(current_chunk.strip())
        
        return chunks
    
    def _extract_metadata(self, filename: str, text: str) -> Dict[str, Any]:
        metadata = {
            "filename": filename,
            "file_type": "pdf"
        }
        
        match = re.match(r'(\d{6})_(\d{8})_(.+)\.pdf', filename)
        if match:
            metadata["stock_code"] = match.group(1)
            metadata["date"] = match.group(2)
            metadata["company"] = match.group(3)
        
        year_match = re.search(r'(\d{4})年', text[:500])
        if year_match:
            metadata["year"] = year_match.group(1)
        
        if "年报" in text[:500]:
            metadata["report_type"] = "年报"
        elif "半年报" in text[:500] or "中期报告" in text[:500]:
            metadata["report_type"] = "半年报"
        elif "季报" in text[:500]:
            metadata["report_type"] = "季报"
        
        return metadata
