from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DocumentSourceType(str, Enum):
    upload = "upload"
    url = "url"
    email = "email"
    wiki = "wiki"
    policy = "policy"
    minutes = "minutes"
    contract = "contract"
    other = "other"


class DocumentStatus(str, Enum):
    pending = "pending"
    processing = "processing"
    ready = "ready"
    failed = "failed"
    archived = "archived"


class IngestionStatus(str, Enum):
    queued = "queued"
    running = "running"
    succeeded = "succeeded"
    failed = "failed"
    cancelled = "cancelled"


class DocumentVersionSummary(BaseModel):
    id: UUID
    document_id: UUID
    version_number: int
    content_sha256: str
    mime_type: Optional[str] = None
    byte_size: Optional[int] = None
    storage_path: Optional[str] = None
    valid_from: datetime
    valid_until: Optional[datetime] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    chunk_count: int = 0


class DocumentChunkResponse(BaseModel):
    id: UUID
    document_version_id: UUID
    chunk_index: int
    content: str
    token_count: Optional[int] = None
    char_start: Optional[int] = None
    char_end: Optional[int] = None
    page_number: Optional[int] = None


class IngestionJobResponse(BaseModel):
    id: UUID
    org_id: UUID
    document_id: Optional[UUID] = None
    status: IngestionStatus
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    created_at: datetime


class DocumentSummary(BaseModel):
    id: UUID
    org_id: UUID
    title: str
    source_type: DocumentSourceType
    source_uri: Optional[str] = None
    content_sha256: str
    status: DocumentStatus
    current_version_id: Optional[UUID] = None
    version_count: int = 1
    ingested_at: Optional[datetime] = None
    created_by: Optional[UUID] = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailResponse(DocumentSummary):
    extracted_text: Optional[str] = None
    ocr_metadata: Optional[Dict[str, Any]] = None
    current_version: Optional[DocumentVersionSummary] = None
    versions: List[DocumentVersionSummary] = []
    chunks: List[DocumentChunkResponse] = []
    jobs: List[IngestionJobResponse] = []


class DocumentUploadResponse(BaseModel):
    duplicate: bool
    duplicate_reason: Optional[str] = None
    document: DocumentSummary
    version: DocumentVersionSummary
    job: IngestionJobResponse
    ocr_metadata: Optional[Dict[str, Any]] = None


class OCRVerifyRequest(BaseModel):
    corrected_text: str = Field(min_length=1, max_length=200000)
    notes: Optional[str] = Field(default=None, max_length=1000)
