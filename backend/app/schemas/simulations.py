from datetime import date, datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SimulationStatus(str, Enum):
    draft = "draft"
    running = "running"
    completed = "completed"
    failed = "failed"
    archived = "archived"


class SimulationAction(str, Enum):
    add_claim = "add_claim"
    modify_claim = "modify_claim"
    retire_claim = "retire_claim"
    add_dependency = "add_dependency"
    remove_dependency = "remove_dependency"


class SimulationChangeInput(BaseModel):
    action: SimulationAction
    claim_id: Optional[UUID] = None
    proposed_statement: Optional[str] = Field(default=None, max_length=4000)
    proposed_value: Optional[str] = Field(default=None, max_length=1000)
    proposed_unit: Optional[str] = Field(default=None, max_length=64)
    proposed_scope: Optional[str] = Field(default=None, max_length=1000)
    proposed_effective_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class SimulationCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=2000)
    baseline_as_of: Optional[datetime] = None
    changes: List[SimulationChangeInput] = Field(..., min_length=1)


class SimulationChangeResponse(BaseModel):
    id: UUID
    action: SimulationAction
    claim_id: Optional[UUID] = None
    claim_key: Optional[str] = None
    current_statement: Optional[str] = None
    current_value: Optional[str] = None
    current_unit: Optional[str] = None
    payload: Dict[str, Any] = {}
    sort_order: int


class SimulationImpactResponse(BaseModel):
    id: UUID
    affected_claim_id: Optional[UUID] = None
    affected_claim_key: Optional[str] = None
    affected_decision_id: Optional[UUID] = None
    affected_decision_title: Optional[str] = None
    impact_severity: str
    explanation: str
    is_ai_suggestion: bool = False


class SimulationDecisionRequest(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=1000)
    link_decision_id: Optional[UUID] = None


class SimulationSummary(BaseModel):
    id: UUID
    org_id: UUID
    name: str
    description: Optional[str] = None
    status: SimulationStatus
    baseline_as_of: datetime
    created_at: datetime
    completed_at: Optional[datetime] = None
    change_count: int = 0
    impact_count: int = 0


class SimulationDetailResponse(SimulationSummary):
    changes: List[SimulationChangeResponse] = []
    deterministic_impacts: List[SimulationImpactResponse] = []
    ai_suggestions: List[SimulationImpactResponse] = []
    impacted_documents: List[str] = []
