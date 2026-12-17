from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.contradictions import (
    ContradictionDetailResponse,
    ContradictionReviewRequest,
    ContradictionScanResponse,
    ContradictionSummary,
)
from app.services import contradictions as contradiction_service

router = APIRouter(prefix="/orgs/{org_id}/contradictions", tags=["contradictions"])


@router.get("", response_model=List[ContradictionSummary])
def list_contradictions(
    org_id: UUID,
    c_status: Optional[str] = Query(default=None, alias="status"),
    severity: Optional[str] = Query(default=None),
    contradiction_type: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[ContradictionSummary]:
    with rls_session(user) as db:
        return contradiction_service.list_contradictions(
            db, user, org_id, c_status=c_status, severity=severity, contradiction_type=contradiction_type
        )


@router.post("/scan", response_model=ContradictionScanResponse)
def scan_contradictions(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ContradictionScanResponse:
    with rls_session(user) as db:
        return contradiction_service.scan_contradictions(db, user, org_id)


@router.get("/{contradiction_id}", response_model=ContradictionDetailResponse)
def get_contradiction(
    org_id: UUID,
    contradiction_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ContradictionDetailResponse:
    with rls_session(user) as db:
        return contradiction_service.get_contradiction_detail(db, user, org_id, contradiction_id)


@router.post("/{contradiction_id}/review", response_model=ContradictionDetailResponse)
def review_contradiction(
    org_id: UUID,
    contradiction_id: UUID,
    payload: ContradictionReviewRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ContradictionDetailResponse:
    with rls_session(user) as db:
        return contradiction_service.review_contradiction(db, user, org_id, contradiction_id, payload)
