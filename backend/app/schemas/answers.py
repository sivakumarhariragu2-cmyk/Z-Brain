from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.claims import ClaimLifecycleStatus


class AskQuestionRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=4000)
    as_of: Optional[datetime] = None


class AnswerCitationResponse(BaseModel):
    claim_id: UUID
    claim_key: str
    claim_version_id: UUID
    statement: str
    lifecycle_status: ClaimLifecycleStatus
    evidence_status: str  # verified | disputed | outdated | unverified
    confidence: float
    is_disputed: bool
    evidence_span_id: Optional[UUID] = None
    document_id: Optional[UUID] = None
    document_title: Optional[str] = None
    locator: Optional[str] = None
    excerpt: Optional[str] = None
    integrity_ok: Optional[bool] = None


class RelevantContradictionResponse(BaseModel):
    id: UUID
    claim_a_key: str
    claim_a_statement: str
    claim_b_key: str
    claim_b_statement: str
    contradiction_type: Optional[str] = None
    severity: str
    status: str
    description: str


class KnowledgeAnswerResponse(BaseModel):
    query_id: UUID
    answer_id: UUID
    question_text: str
    as_of: datetime
    answer_text: str
    confidence: float
    has_disputes: bool
    insufficient_evidence: bool
    evidence_summary: str  # verified | disputed | partial_unverified | insufficient_evidence
    citations: List[AnswerCitationResponse] = []
    contradictions: List[RelevantContradictionResponse] = []
    created_at: datetime
