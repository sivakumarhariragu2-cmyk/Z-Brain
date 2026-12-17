from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class HistoricalClaimItem(BaseModel):
    claim_id: UUID
    claim_key: str
    claim_version_id: UUID
    version_number: int
    statement: str
    claim_kind: str
    historical_status: str
    confidence: float
    subject: Optional[str] = None
    predicate: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    condition_scope: Optional[str] = None
    effective_date: Optional[date] = None
    uploaded_at: Optional[datetime] = None
    discovered_at: datetime
    version_created_at: datetime
    valid_from: datetime
    valid_until: Optional[datetime] = None
    document_id: Optional[UUID] = None
    document_title: Optional[str] = None
    evidence_excerpt: Optional[str] = None
    changed_after_as_of: bool = False


class HistoricalDocumentItem(BaseModel):
    document_id: UUID
    document_version_id: UUID
    title: str
    version_number: int
    source_type: str
    content_sha256: str
    uploaded_at: datetime
    valid_from: datetime
    valid_until: Optional[datetime] = None


class TimeMachineSnapshotResponse(BaseModel):
    as_of: datetime
    claim_count: int
    document_count: int
    changed_after_count: int
    claims: List[HistoricalClaimItem] = []
    documents: List[HistoricalDocumentItem] = []


class ClaimHistoryVersionItem(BaseModel):
    claim_version_id: UUID
    version_number: int
    statement: str
    claim_kind: str
    confidence: float
    value: Optional[str] = None
    unit: Optional[str] = None
    condition_scope: Optional[str] = None
    effective_date: Optional[date] = None
    uploaded_at: Optional[datetime] = None
    discovered_at: datetime
    version_created_at: datetime
    valid_from: datetime
    valid_until: Optional[datetime] = None
    document_title: Optional[str] = None
    evidence_excerpt: Optional[str] = None


class ClaimHistoryResponse(BaseModel):
    claim_id: UUID
    claim_key: str
    current_status: str
    discovered_at: datetime
    versions: List[ClaimHistoryVersionItem] = []
    lifecycle_events: List[dict] = []


class DocumentHistoryVersionItem(BaseModel):
    document_version_id: UUID
    version_number: int
    content_sha256: str
    mime_type: Optional[str] = None
    byte_size: Optional[int] = None
    uploaded_at: datetime
    valid_from: datetime
    valid_until: Optional[datetime] = None
    chunk_count: int = 0


class DocumentHistoryResponse(BaseModel):
    document_id: UUID
    title: str
    source_type: str
    current_status: str
    versions: List[DocumentHistoryVersionItem] = []


class ClaimDiffItem(BaseModel):
    claim_id: UUID
    claim_key: str
    change_type: str  # added | modified | retired_or_expired
    from_statement: Optional[str] = None
    to_statement: Optional[str] = None
    from_status: Optional[str] = None
    to_status: Optional[str] = None
    from_version_number: Optional[int] = None
    to_version_number: Optional[int] = None


class TimeMachineCompareResponse(BaseModel):
    from_ts: datetime
    to_ts: datetime
    added_claims: List[ClaimDiffItem] = []
    modified_claims: List[ClaimDiffItem] = []
    retired_or_expired_claims: List[ClaimDiffItem] = []
    new_document_versions: List[HistoricalDocumentItem] = []


class HistoricalAskRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=4000)
    as_of: datetime
