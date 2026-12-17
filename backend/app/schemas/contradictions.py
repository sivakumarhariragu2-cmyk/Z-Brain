from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.claims import ClaimLifecycleStatus, EvidenceSpanResponse


class ContradictionType(str, Enum):
    numerical = "numerical"
    temporal = "temporal"
    authority = "authority"
    process = "process"


class ContradictionSeverity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class ContradictionStatus(str, Enum):
    open = "open"
    reviewing = "reviewing"
    confirmed = "confirmed"
    dismissed = "dismissed"
    resolved = "resolved"


class ReviewDecision(str, Enum):
    confirm = "confirm"
    dismiss = "dismiss"
    needs_more_evidence = "needs_more_evidence"
    defer = "defer"


class ContradictionClaimSide(BaseModel):
    claim_id: UUID
    claim_key: str
    lifecycle_status: ClaimLifecycleStatus
    claim_version_id: UUID
    version_number: int
    statement: str
    subject: Optional[str] = None
    predicate: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    condition_scope: Optional[str] = None
    effective_date: Optional[str] = None
    confidence: float
    evidence_spans: List[EvidenceSpanResponse] = []


class ContradictionReviewResponse(BaseModel):
    id: UUID
    contradiction_id: UUID
    reviewer_id: UUID
    reviewer_email: Optional[str] = None
    decision: ReviewDecision
    notes: Optional[str] = None
    created_at: datetime


class ContradictionSummary(BaseModel):
    id: UUID
    org_id: UUID
    claim_version_a_id: UUID
    claim_version_b_id: UUID
    claim_a_key: str
    claim_a_statement: str
    claim_b_key: str
    claim_b_statement: str
    contradiction_type: Optional[ContradictionType] = None
    severity: ContradictionSeverity
    status: ContradictionStatus
    detection_method: str
    confidence: Optional[float] = None
    nli_score: Optional[float] = None
    description: str
    detected_at: datetime


class ContradictionDetailResponse(ContradictionSummary):
    claim_a: ContradictionClaimSide
    claim_b: ContradictionClaimSide
    reviews: List[ContradictionReviewResponse] = []


class ContradictionReviewRequest(BaseModel):
    decision: ReviewDecision
    notes: Optional[str] = Field(default=None, max_length=2000)
    resolve: bool = False


class ContradictionScanResponse(BaseModel):
    scanned_claims: int
    newly_detected: int
    findings: List[ContradictionSummary]
