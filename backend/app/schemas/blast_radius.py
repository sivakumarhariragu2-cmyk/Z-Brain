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


class ImpactLevel(str, Enum):
    direct = "direct"
    indirect = "indirect"
    potential = "potential"


class DependencyCreateRequest(BaseModel):
    from_claim_id: UUID
    to_claim_id: UUID
    dependency_type: DependencyType = DependencyType.impacts
    notes: Optional[str] = Field(default=None, max_length=500)


class DependencyEdgeResponse(BaseModel):
    id: UUID
    from_claim_id: UUID
    from_claim_key: str
    to_claim_id: UUID
    to_claim_key: str
    dependency_type: DependencyType
    notes: Optional[str] = None
    created_at: datetime


class ImpactedClaimItem(BaseModel):
    claim_id: UUID
    claim_key: str
    statement: Optional[str] = None
    lifecycle_status: str
    impact_level: ImpactLevel
    confirmed: bool
    depth: int
    via_type: Optional[DependencyType] = None
    explanation: str
    owner_email: Optional[str] = None
    owner_name: Optional[str] = None


class ImpactedDocumentItem(BaseModel):
    document_id: UUID
    title: str
    source_type: str
    relation_reason: str


class ImpactedContradictionItem(BaseModel):
    contradiction_id: UUID
    claim_a_key: str
    claim_b_key: str
    contradiction_type: Optional[str] = None
    severity: str
    status: str
    description: str


class BlastRadiusAnalysisResponse(BaseModel):
    root_claim_id: UUID
    root_claim_key: str
    root_statement: Optional[str] = None
    root_lifecycle_status: str
    max_depth: int
    impacted_claims: List[ImpactedClaimItem] = []
    edges: List[DependencyEdgeResponse] = []
    impacted_documents: List[ImpactedDocumentItem] = []
    related_contradictions: List[ImpactedContradictionItem] = []
    responsible_owners: List[str] = []


class DiscoveredCandidate(BaseModel):
    from_claim_id: UUID
    from_claim_key: str
    to_claim_id: UUID
    to_claim_key: str
    to_statement: Optional[str] = None
    suggested_type: DependencyType
    reason: str
