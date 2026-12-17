from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DebtCategory(str, Enum):
    stale_knowledge = "stale_knowledge"
    unverified_knowledge = "unverified_knowledge"
    contradictory_knowledge = "contradictory_knowledge"
    low_confidence = "low_confidence"
    ownership_review = "ownership_review"
    documentation_gap = "documentation_gap"


class DebtSeverity(str, Enum):
    low = "low"
    medium = "medium"
    high = "high"
    critical = "critical"


class DebtStatus(str, Enum):
    open = "open"
    in_progress = "in_progress"
    blocked = "blocked"
    resolved = "resolved"


class DebtAuditEntry(BaseModel):
    action: str
    actor_email: Optional[str] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime


class KnowledgeDebtItemResponse(BaseModel):
    id: UUID
    org_id: UUID
    category: DebtCategory
    debt_type: str
    title: str
    reason: str
    recommended_action: str
    severity: DebtSeverity
    status: DebtStatus
    severity_weight: int
    claim_id: Optional[UUID] = None
    claim_key: Optional[str] = None
    subject: Optional[str] = None
    document_id: Optional[UUID] = None
    document_title: Optional[str] = None
    document_version_number: Optional[int] = None
    contradiction_id: Optional[UUID] = None
    gap_id: Optional[UUID] = None
    assigned_to: Optional[UUID] = None
    assigned_to_email: Optional[str] = None
    evidence_excerpt: Optional[str] = None
    detected_at: datetime
    resolved_at: Optional[datetime] = None
    history: List[DebtAuditEntry] = []


class DebtCategoryBreakdown(BaseModel):
    category: DebtCategory
    label: str
    open_count: int
    resolved_count: int
    weighted_points: int
    share_pct: float
    rule_summary: str


class DebtDistributionItem(BaseModel):
    label: str
    open_count: int
    weighted_points: int


class DebtSnapshotResponse(BaseModel):
    id: UUID
    captured_at: datetime
    overall_score: float
    score_breakdown: Dict[str, Any] = {}
    open_contradiction_count: int
    stale_claim_count: int
    missing_evidence_count: int
    coverage_gap_count: int
    undocumented_decision_count: int
    expired_policy_count: int
    notes: Optional[str] = None


class KnowledgeDebtSummaryResponse(BaseModel):
    org_id: UUID
    has_knowledge_records: bool
    overall_score: float
    health_band: str
    raw_weighted_points: int
    total_open_items: int
    total_resolved_items: int
    affected_claims_count: int
    critical_count: int
    high_count: int
    stale_claims_count: int
    verified_claims_count: int
    previous_score: Optional[float] = None
    score_delta: Optional[float] = None
    has_historical_comparison: bool
    methodology_summary: str
    severity_thresholds: Dict[str, str]
    categories: List[DebtCategoryBreakdown]
    by_document: List[DebtDistributionItem]
    by_subject: List[DebtDistributionItem]


class KnowledgeDebtListResponse(BaseModel):
    items: List[KnowledgeDebtItemResponse]
    total: int
    limit: int
    offset: int


class DebtAssignRequest(BaseModel):
    assignee_user_id: UUID
    notes: Optional[str] = Field(default=None, max_length=500)


class DebtRemediationRequest(BaseModel):
    status: DebtStatus
    notes: Optional[str] = Field(default=None, max_length=1000)


class DebtRecalculateRequest(BaseModel):
    capture_snapshot: bool = True
    notes: Optional[str] = Field(default=None, max_length=500)
