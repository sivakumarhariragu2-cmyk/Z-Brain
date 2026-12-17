from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.blast_radius import (
    BlastRadiusAnalysisResponse,
    DependencyCreateRequest,
    DependencyEdgeResponse,
    DiscoveredCandidate,
)
from app.services import blast_radius as br_service

router = APIRouter(prefix="/orgs/{org_id}/blast-radius", tags=["blast-radius"])


@router.get("/dependencies", response_model=List[DependencyEdgeResponse])
def list_dependencies(
    org_id: UUID,
    claim_id: Optional[UUID] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[DependencyEdgeResponse]:
    with rls_session(user) as db:
        return br_service.list_dependencies(db, user, org_id, claim_id=claim_id)


@router.post("/dependencies", response_model=DependencyEdgeResponse, status_code=status.HTTP_201_CREATED)
def create_dependency(
    org_id: UUID,
    payload: DependencyCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DependencyEdgeResponse:
    with rls_session(user) as db:
        return br_service.create_dependency(db, user, org_id, payload)


@router.delete("/dependencies/{dep_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_dependency(
    org_id: UUID,
    dep_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    with rls_session(user) as db:
        br_service.delete_dependency(db, user, org_id, dep_id)


@router.get("/claims/{claim_id}/discover", response_model=List[DiscoveredCandidate])
def discover_dependencies(
    org_id: UUID,
    claim_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[DiscoveredCandidate]:
    with rls_session(user) as db:
        return br_service.discover_potential_dependencies(db, user, org_id, claim_id)


@router.get("/claims/{claim_id}", response_model=BlastRadiusAnalysisResponse)
def analyze_blast_radius(
    org_id: UUID,
    claim_id: UUID,
    max_depth: int = Query(default=8, ge=1, le=12),
    user: AuthenticatedUser = Depends(get_current_user),
) -> BlastRadiusAnalysisResponse:
    with rls_session(user) as db:
        return br_service.analyze_blast_radius(db, user, org_id, claim_id, max_depth=max_depth)
