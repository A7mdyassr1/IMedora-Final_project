"""A retrieved RAG chunk with its score and the document metadata that is actually known."""
from typing import Optional

from pydantic import BaseModel


class RetrievedChunk(BaseModel):
    chunk_id: str
    document_id: str
    document_name: Optional[str] = None
    text: str
    score: float
    page: Optional[int] = None
    device_category: Optional[str] = None
    manufacturer: Optional[str] = None
    model: Optional[str] = None
    source: Optional[str] = None
