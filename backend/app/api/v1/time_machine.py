from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.answers import KnowledgeAnswerResponse
from app.schemas.time_machine import (
    ClaimHistoryResponse,
    DocumentHistoryResponse,
    HistoricalAskRequest,
    TimeMachineCompareResponse,
    TimeMachineSnapshotResponse,
)
from app.services import time_machine as tm_service

router = APIRouter(prefix="/orgs/{org_id}/time-machine", tags=["time-machine"])


@router.get("/snapshot", response_model=TimeMachineSnapshotResponse)
def get_snapshot(
    org_id: UUID,
    as_of: datetime = Query(...),
    user: AuthenticatedUser = Depends(get_current_user),
) -> TimeMachineSnapshotResponse:
    with rls_session(user) as db:
        return tm_service.get_snapshot(db, user, org_id, as_of)


@router.get("/claims/{claim_id}/history", response_model=ClaimHistoryResponse)
def get_claim_history(
    org_id: UUID,
    claim_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> ClaimHistoryResponse:
    with rls_session(user) as db:
        return tm_service.get_claim_history(db, user, org_id, claim_id)


@router.get("/documents/{document_id}/history", response_model=DocumentHistoryResponse)
def get_document_history(
    org_id: UUID,
    document_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> DocumentHistoryResponse:
    with rls_session(user) as db:
        return tm_service.get_document_history(db, user, org_id, document_id)


@router.get("/compare", response_model=TimeMachineCompareResponse)
def compare_snapshots(
    org_id: UUID,
    from_ts: datetime = Query(..., alias="from"),
    to_ts: datetime = Query(..., alias="to"),
    user: AuthenticatedUser = Depends(get_current_user),
) -> TimeMachineCompareResponse:
    with rls_session(user) as db:
        return tm_service.compare_snapshots(db, user, org_id, from_ts, to_ts)


@router.post("/ask", response_model=KnowledgeAnswerResponse)
def ask_historical(
    org_id: UUID,
    payload: HistoricalAskRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeAnswerResponse:
    with rls_session(user) as db:
        return tm_service.ask_historical(db, user, org_id, payload)
