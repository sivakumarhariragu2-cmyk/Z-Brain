from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class GapCategory(str, Enum):
    missing_process = "missing_process"
    missing_decision = "missing_decision"
    missing_policy = "missing_policy"
    missing_ownership = "missing_ownership"
    missing_operational = "missing_operational"
    contradiction_gap = "contradiction_gap"


class GapSeverity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class GapStatus(str, Enum):
    open = "open"
    in_progress = "in_progress"
    blocked = "blocked"
    resolved = "resolved"


class InterviewType(str, Enum):
    process_discovery = "process_discovery"
    policy_clarification = "policy_clarification"
    decision_explanation = "decision_explanation"
    operational_capture = "operational_capture"
    ownership_clarification = "ownership_clarification"
    contradiction_resolution = "contradiction_resolution"


class InterviewStatus(str, Enum):
    draft = "draft"
    scheduled = "scheduled"
    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class QuestionStatus(str, Enum):
    unanswered = "unanswered"
    answered = "answered"
    skipped = "skipped"
    needs_followup = "needs_followup"


class KnowledgeGapResponse(BaseModel):
    id: UUID
    org_id: UUID
    title: str
    description: Optional[str] = None
    category: GapCategory
    severity: GapSeverity
    priority_score: int
    reason: str
    business_impact: str
    status: GapStatus
    affected_refs: List[str] = []
    recommended_questions: List[str] = []
    suggested_participants: List[str] = []
    interview_count: int = 0
    approved_claims_count: int = 0
    created_at: datetime


class GapListResponse(BaseModel):
    items: List[KnowledgeGapResponse]
    total: int
    limit: int
    offset: int


class InterviewCreateRequest(BaseModel):
    gap_id: Optional[UUID] = None
    title: str = Field(min_length=3, max_length=250)
    description: Optional[str] = Field(default=None, max_length=2000)
    interview_type: InterviewType = InterviewType.process_discovery
    priority: GapSeverity = GapSeverity.medium
    interviewer_id: Optional[UUID] = None
    interviewee_id: Optional[UUID] = None
    scheduled_at: Optional[datetime] = None


class InterviewUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=3, max_length=250)
    description: Optional[str] = Field(default=None, max_length=2000)
    interview_type: Optional[InterviewType] = None
    priority: Optional[GapSeverity] = None
    interviewer_id: Optional[UUID] = None
    interviewee_id: Optional[UUID] = None
    scheduled_at: Optional[datetime] = None
    status: Optional[InterviewStatus] = None


class QuestionCreateRequest(BaseModel):
    prompt: str = Field(min_length=5, max_length=2000)
    sort_order: Optional[int] = None


class QuestionStatusRequest(BaseModel):
    status: QuestionStatus


class ResponseCreateRequest(BaseModel):
    answer_text: str = Field(min_length=2, max_length=8000)
    notes: Optional[str] = Field(default=None, max_length=2000)
    supporting_document_id: Optional[UUID] = None
    question_status: QuestionStatus = QuestionStatus.answered


class InterviewResponseItem(BaseModel):
    id: UUID
    question_id: UUID
    answer_text: str
    notes: Optional[str] = None
    supporting_document_id: Optional[UUID] = None
    captured_claim_id: Optional[UUID] = None
    responder_id: Optional[UUID] = None
    responder_email: Optional[str] = None
    created_at: datetime


class InterviewQuestionItem(BaseModel):
    id: UUID
    interview_id: UUID
    gap_id: Optional[UUID] = None
    prompt: str
    sort_order: int
    is_ai_generated: bool = False
    status: QuestionStatus = QuestionStatus.unanswered
    responses: List[InterviewResponseItem] = []
    created_at: datetime


class CandidateClaimItem(BaseModel):
    candidate_id: str
    statement: str
    claim_kind: str
    subject: Optional[str] = None
    predicate: Optional[str] = None
    value: Optional[str] = None
    unit: Optional[str] = None
    confidence: float
    source_question_id: UUID
    source_response_id: UUID
    source_excerpt: str
    duplicate_warning: Optional[str] = None
    contradiction_warning: Optional[str] = None
    status: str = "pending_review"
    created_claim_id: Optional[UUID] = None


class InterviewDetailResponse(BaseModel):
    id: UUID
    org_id: UUID
    gap_id: Optional[UUID] = None
    gap_title: Optional[str] = None
    title: str
    description: Optional[str] = None
    interview_type: InterviewType = InterviewType.process_discovery
    priority: GapSeverity = GapSeverity.medium
    status: InterviewStatus
    interviewer_id: Optional[UUID] = None
    interviewer_email: Optional[str] = None
    interviewee_id: Optional[UUID] = None
    interviewee_email: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    created_at: datetime
    questions: List[InterviewQuestionItem] = []
    candidates: List[CandidateClaimItem] = []


class GapInterviewMetricsResponse(BaseModel):
    total_gaps: int
    open_gaps: int
    resolved_gaps: int
    critical_high_gaps: int
    by_category: Dict[str, int] = {}
    total_interviews: int
    scheduled_interviews: int
    completed_interviews: int
    incomplete_interviews: int
    questions_answered: int
    questions_followup: int
    claims_extracted: int
    claims_approved: int
