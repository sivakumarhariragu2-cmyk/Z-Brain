from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.lineage import (
    DecisionCreateRequest,
    DecisionLineageResponse,
    DecisionLinkCreateRequest,
    DecisionResponse,
    DecisionStatusUpdateRequest,
)
from app.services import lineage as lineage_service

router = APIRouter(prefix="/orgs/{org_id}/decisions", tags=["decision-lineage"])


@router.get("", response_model=List[DecisionResponse])
def list_decisions(
    org_id: UUID,
    search: Optional[str] = Query(default=None),
    d_status: Optional[str] = Query(default=None, alias="status"),
    decision_type: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[DecisionResponse]:
    with rls_session(user) as db:
        return lineage_service.list_decisions(
            db, user, org_id, search=search, d_status=d_status, decision_type=decision_type
        )


@router.post("", response_model=DecisionResponse, status_code=status.HTTP_201_CREATED)
def create_decision(
    org_id: UUID,
    payload: DecisionCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DecisionResponse:
    with rls_session(user) as db:
        return lineage_service.create_decision(db, user, org_id, payload)


@router.get("/{decision_id}/lineage", response_model=DecisionLineageResponse)
def get_decision_lineage(
    org_id: UUID,
    decision_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DecisionLineageResponse:
    with rls_session(user) as db:
        return lineage_service.get_decision_lineage(db, user, org_id, decision_id)


@router.post("/{decision_id}/links", response_model=DecisionResponse)
def add_decision_link(
    org_id: UUID,
    decision_id: UUID,
    payload: DecisionLinkCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DecisionResponse:
    with rls_session(user) as db:
        return lineage_service.add_decision_link(db, user, org_id, decision_id, payload)


@router.patch("/{decision_id}/status", response_model=DecisionResponse)
def update_decision_status(
    org_id: UUID,
    decision_id: UUID,
    payload: DecisionStatusUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DecisionResponse:
    with rls_session(user) as db:
        return lineage_service.update_decision_status(db, user, org_id, decision_id, payload)
