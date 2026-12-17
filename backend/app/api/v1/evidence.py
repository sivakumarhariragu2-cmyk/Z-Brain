from uuid import UUID

from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.evidence import (
    EvidenceIntegrityItem,
    EvidenceIntegrityReport,
    ReverifyRequest,
)
from app.services import evidence as ev_service

router = APIRouter(prefix="/orgs/{org_id}/evidence", tags=["evidence-integrity"])


@router.get("/integrity", response_model=EvidenceIntegrityReport)
def get_integrity(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> EvidenceIntegrityReport:
    with rls_session(user) as db:
        return ev_service.get_integrity_report(db, user, org_id)


@router.post("/verify", response_model=EvidenceIntegrityReport)
def verify_integrity(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> EvidenceIntegrityReport:
    with rls_session(user) as db:
        return ev_service.verify_and_record_integrity(db, user, org_id)


@router.post("/{span_id}/reverify", response_model=EvidenceIntegrityItem)
def reverify_span(
    org_id: UUID,
    span_id: UUID,
    payload: ReverifyRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> EvidenceIntegrityItem:
    with rls_session(user) as db:
        return ev_service.reverify_span(db, user, org_id, span_id, payload)
