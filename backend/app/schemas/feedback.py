from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class FeedbackTargetType(str, Enum):
    answer = "answer"
    claim = "claim"
    contradiction = "contradiction"
    citation = "citation"
    interview = "interview"


class FeedbackStatus(str, Enum):
    pending = "pending"
    assigned = "assigned"
    accepted = "accepted"
    dismissed = "dismissed"
    corrected = "corrected"
    approved = "approved"


class FeedbackCreateRequest(BaseModel):
    target_type: FeedbackTargetType
    target_id: UUID
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    is_helpful: Optional[bool] = None
    is_false_positive: bool = False
    reason: Optional[str] = Field(default=None, max_length=500)
    comment: Optional[str] = Field(default=None, max_length=2000)
    correction_text: Optional[str] = Field(default=None, max_length=4000)
    proposed_value: Optional[str] = Field(default=None, max_length=1000)
    proposed_unit: Optional[str] = Field(default=None, max_length=64)


class FeedbackAssignRequest(BaseModel):
    assignee_user_id: UUID
    notes: Optional[str] = Field(default=None, max_length=500)


class FeedbackReviewRequest(BaseModel):
    status: FeedbackStatus
    notes: Optional[str] = Field(default=None, max_length=2000)
    correction_text: Optional[str] = Field(default=None, max_length=4000)
    proposed_value: Optional[str] = Field(default=None, max_length=1000)
    proposed_unit: Optional[str] = Field(default=None, max_length=64)


class FeedbackApproveCorrectionRequest(BaseModel):
    notes: Optional[str] = Field(default=None, max_length=1000)


class FeedbackAuditItem(BaseModel):
    action: str
    actor_email: Optional[str] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime


class FeedbackItemResponse(BaseModel):
    id: UUID
    org_id: UUID
    target_type: FeedbackTargetType
    target_id: UUID
    target_label: Optional[str] = None
    status: FeedbackStatus
    rating: Optional[int] = None
    is_helpful: Optional[bool] = None
    is_false_positive: bool = False
    correction_text: Optional[str] = None
    proposed_value: Optional[str] = None
    proposed_unit: Optional[str] = None
    comment: Optional[str] = None
    created_by: Optional[UUID] = None
    created_by_email: Optional[str] = None
    assigned_to: Optional[UUID] = None
    assigned_to_email: Optional[str] = None
    created_at: datetime
    history: List[FeedbackAuditItem] = []


class LearningRecommendation(BaseModel):
    area: str
    signal: str
    recommendation: str


class FeedbackAnalyticsResponse(BaseModel):
    total_feedback: int
    pending_count: int
    accepted_count: int
    dismissed_count: int
    corrected_count: int
    approved_count: int
    false_positive_count: int
    by_target_type: Dict[str, int] = {}
    recommendations: List[LearningRecommendation] = []
