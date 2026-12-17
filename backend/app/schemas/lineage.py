from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class DependencyType(str, Enum):
    depends_on = "depends_on"
    derived_from = "derived_from"
    impacts = "impacts"
    constrains = "constrains"
    implements = "implements"


class DecisionType(str, Enum):
    policy = "policy"
    operational = "operational"
    exception = "exception"
    investment = "investment"


class DecisionStatus(str, Enum):
    proposed = "proposed"
    approved = "approved"
    rejected = "rejected"
    reversed = "reversed"
    expired = "expired"


class DecisionEntityType(str, Enum):
    claim = "claim"
    document = "document"
    contradiction = "contradiction"
    simulation = "simulation"


class DecisionRelation(str, Enum):
    based_on = "based_on"
    implements = "implements"
    supersedes = "supersedes"
    conflicts_with = "conflicts_with"
    simulated_by = "simulated_by"


class ClaimDependencyCreateRequest(BaseModel):
    from_claim_id: UUID
    to_claim_id: UUID
    dependency_type: DependencyType = DependencyType.impacts
    notes: Optional[str] = Field(default=None, max_length=500)


class ClaimDependencyEdge(BaseModel):
    id: UUID
    from_claim_id: UUID
    from_claim_key: str
    to_claim_id: UUID
    to_claim_key: str
    dependency_type: DependencyType
    notes: Optional[str] = None


class BlastRadiusNode(BaseModel):
    claim_id: UUID
    claim_key: str
    statement: Optional[str] = None
    lifecycle_status: str
    depth: int
    via_type: Optional[DependencyType] = None
    owner_email: Optional[str] = None


class RelatedDocumentRef(BaseModel):
    document_id: UUID
    title: str


class RelatedDecisionRef(BaseModel):
    decision_id: UUID
    title: str
    status: DecisionStatus


class BlastRadiusResponse(BaseModel):
    root_claim_id: UUID
    root_claim_key: str
    root_statement: Optional[str] = None
    impacted_claims: List[BlastRadiusNode] = []
    edges: List[ClaimDependencyEdge] = []
    related_documents: List[RelatedDocumentRef] = []
    affected_decisions: List[RelatedDecisionRef] = []
    responsible_owners: List[str] = []


class DecisionCreateRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)
    rationale: Optional[str] = Field(default=None, max_length=4000)
    decision_type: DecisionType = DecisionType.policy
    status: DecisionStatus = DecisionStatus.proposed


class DecisionStatusUpdateRequest(BaseModel):
    status: DecisionStatus


class DecisionLinkCreateRequest(BaseModel):
    entity_type: DecisionEntityType
    entity_id: UUID
    relation: DecisionRelation = DecisionRelation.based_on


class DecisionLinkResponse(BaseModel):
    id: UUID
    decision_id: UUID
    entity_type: DecisionEntityType
    entity_id: UUID
    relation: DecisionRelation
    entity_label: Optional[str] = None
    created_at: datetime


class DecisionResponse(BaseModel):
    id: UUID
    org_id: UUID
    title: str
    rationale: Optional[str] = None
    decision_type: DecisionType
    status: DecisionStatus
    decided_at: Optional[datetime] = None
    decided_by: Optional[UUID] = None
    decided_by_email: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    links: List[DecisionLinkResponse] = []


class LineageClaimItem(BaseModel):
    claim_id: UUID
    claim_key: str
    statement: Optional[str] = None
    lifecycle_status: str
    relation: DecisionRelation
    stance: str  # supporting | opposing
    is_disputed: bool
    changed_since_decision: bool
    evidence_excerpts: List[str] = []


class LineageDocumentItem(BaseModel):
    document_id: UUID
    title: str
    status: str
    relation: DecisionRelation
    stance: str
    changed_since_decision: bool


class LineageReviewItem(BaseModel):
    reviewer_email: Optional[str] = None
    decision: str
    notes: Optional[str] = None
    created_at: datetime


class LineageContradictionItem(BaseModel):
    contradiction_id: UUID
    claim_a_key: str
    claim_b_key: str
    contradiction_type: Optional[str] = None
    status: str
    description: str
    relation: DecisionRelation
    reviews: List[LineageReviewItem] = []


class DecisionTimelineEvent(BaseModel):
    action: str
    actor_email: Optional[str] = None
    metadata: dict = {}
    created_at: datetime


class DecisionLineageResponse(BaseModel):
    decision: DecisionResponse
    supporting_claims: List[LineageClaimItem] = []
    opposing_claims: List[LineageClaimItem] = []
    documents: List[LineageDocumentItem] = []
    contradictions: List[LineageContradictionItem] = []
    has_outdated_or_disputed_evidence: bool = False
    timeline: List[DecisionTimelineEvent] = []
