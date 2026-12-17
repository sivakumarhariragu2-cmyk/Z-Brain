from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.claims import (
    ClaimCreateRequest,
    ClaimDetailResponse,
    ClaimExtractResponse,
    ClaimSummary,
    ClaimTransitionRequest,
    ClaimVersionCreateRequest,
)
from app.services import claim_extraction
from app.services import claims as claim_service

router = APIRouter(prefix="/orgs/{org_id}/claims", tags=["claims"])


@router.get("", response_model=List[ClaimSummary])
def list_claims(
    org_id: UUID,
    search: Optional[str] = Query(default=None),
    lifecycle_status: Optional[str] = Query(default=None, alias="status"),
    claim_kind: Optional[str] = Query(default=None, alias="kind"),
    min_confidence: Optional[float] = Query(default=None, ge=0.0, le=1.0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[ClaimSummary]:
    with rls_session(user) as db:
        return claim_service.list_claims(
            db,
            user,
            org_id,
            search=search,
            lifecycle_status=lifecycle_status,
            claim_kind=claim_kind,
            min_confidence=min_confidence,
        )


@router.post("", response_model=ClaimDetailResponse, status_code=status.HTTP_201_CREATED)
def create_claim(
    org_id: UUID,
    payload: ClaimCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimDetailResponse:
    with rls_session(user) as db:
        return claim_service.create_claim(db, user, org_id, payload)


@router.post("/extract/{doc_id}", response_model=ClaimExtractResponse)
def extract_from_document(
    org_id: UUID,
    doc_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimExtractResponse:
    with rls_session(user) as db:
        return claim_extraction.extract_claims_for_document(db, user, org_id, doc_id)


@router.get("/{claim_id}", response_model=ClaimDetailResponse)
def get_claim(
    org_id: UUID,
    claim_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimDetailResponse:
    with rls_session(user) as db:
        return claim_service.get_claim_detail(db, user, org_id, claim_id)


@router.post("/{claim_id}/versions", response_model=ClaimDetailResponse, status_code=status.HTTP_201_CREATED)
def create_claim_version(
    org_id: UUID,
    claim_id: UUID,
    payload: ClaimVersionCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimDetailResponse:
    with rls_session(user) as db:
        return claim_service.create_claim_version(db, user, org_id, claim_id, payload)


@router.post("/{claim_id}/transition", response_model=ClaimDetailResponse)
def transition_claim(
    org_id: UUID,
    claim_id: UUID,
    payload: ClaimTransitionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimDetailResponse:
    with rls_session(user) as db:
        return claim_service.transition_claim_lifecycle(db, user, org_id, claim_id, payload)
