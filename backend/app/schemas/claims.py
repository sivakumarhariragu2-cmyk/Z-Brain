from datetime import date, datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class ClaimLifecycleStatus(str, Enum):
    draft = "draft"
    proposed = "proposed"
    under_review = "under_review"
    verified = "verified"
    active = "active"
    disputed = "disputed"
    superseded = "superseded"
    retired = "retired"
    expired = "expired"


class ClaimKind(str, Enum):
    fact = "fact"
    policy = "policy"
    decision = "decision"
    metric = "metric"
    assumption = "assumption"
    obligation = "obligation"


class EvidenceSpanResponse(BaseModel):
    id: UUID
    claim_version_id: UUID
    document_version_id: UUID
    document_id: Optional[UUID] = None
    document_title: Optional[str] = None
    chunk_id: Optional[UUID] = None
    char_start: int
    char_end: int
    excerpt: str
    excerpt_sha256: str
    locator: Optional[str] = None
    integrity_ok: bool


class ClaimVersionResponse(BaseModel):
    id: UUID
    claim_id: UUID
    version_number: int
    statement: str
    claim_kind: ClaimKind
    confidence: float
    subject: Optional[str] = None
    predicate: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    condition_scope: Optional[str] = None
    effective_date: Optional[date] = None
    owner_id: Optional[UUID] = None
    valid_from: datetime
    valid_until: Optional[datetime] = None
    supersedes_version_id: Optional[UUID] = None
    created_by: Optional[UUID] = None
    created_at: datetime


class ClaimLifecycleEventResponse(BaseModel):
    id: UUID
    claim_id: UUID
    from_status: Optional[ClaimLifecycleStatus] = None
    to_status: ClaimLifecycleStatus
    reason: Optional[str] = None
    actor_id: Optional[UUID] = None
    occurred_at: datetime


class ClaimSummary(BaseModel):
    id: UUID
    org_id: UUID
    claim_key: str
    lifecycle_status: ClaimLifecycleStatus
    current_version_id: Optional[UUID] = None
    statement: Optional[str] = None
    claim_kind: Optional[ClaimKind] = None
    confidence: Optional[float] = None
    subject: Optional[str] = None
    predicate: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    condition_scope: Optional[str] = None
    effective_date: Optional[date] = None
    version_count: int = 1
    created_at: datetime
    updated_at: datetime


class ClaimDetailResponse(ClaimSummary):
    current_version: Optional[ClaimVersionResponse] = None
    versions: List[ClaimVersionResponse] = []
    evidence_spans: List[EvidenceSpanResponse] = []
    lifecycle_events: List[ClaimLifecycleEventResponse] = []
    allowed_transitions: List[ClaimLifecycleStatus] = []


class ClaimCreateRequest(BaseModel):
    statement: str = Field(..., min_length=1, max_length=4000)
    claim_kind: ClaimKind = ClaimKind.fact
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    subject: Optional[str] = Field(default=None, max_length=500)
    predicate: Optional[str] = Field(default=None, max_length=200)
    value: Optional[str] = Field(default=None, max_length=1000)
    unit: Optional[str] = Field(default=None, max_length=64)
    condition_scope: Optional[str] = Field(default=None, max_length=1000)
    effective_date: Optional[date] = None
    owner_id: Optional[UUID] = None
    document_version_id: UUID
    char_start: int = Field(..., ge=0)
    char_end: int = Field(..., gt=0)
    excerpt: str = Field(..., min_length=1)
    locator: Optional[str] = None
    lifecycle_status: ClaimLifecycleStatus = ClaimLifecycleStatus.proposed


class ClaimVersionCreateRequest(BaseModel):
    statement: str = Field(..., min_length=1, max_length=4000)
    claim_kind: ClaimKind = ClaimKind.fact
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    subject: Optional[str] = Field(default=None, max_length=500)
    predicate: Optional[str] = Field(default=None, max_length=200)
    value: Optional[str] = Field(default=None, max_length=1000)
    unit: Optional[str] = Field(default=None, max_length=64)
    condition_scope: Optional[str] = Field(default=None, max_length=1000)
    effective_date: Optional[date] = None
    owner_id: Optional[UUID] = None
    document_version_id: Optional[UUID] = None
    char_start: Optional[int] = Field(default=None, ge=0)
    char_end: Optional[int] = Field(default=None, gt=0)
    excerpt: Optional[str] = None
    locator: Optional[str] = None


class ClaimTransitionRequest(BaseModel):
    to_status: ClaimLifecycleStatus
    reason: Optional[str] = Field(default=None, max_length=500)


class ClaimExtractResponse(BaseModel):
    document_id: UUID
    document_version_id: UUID
    extracted_count: int
    skipped_duplicates: int
    claims: List[ClaimSummary]
