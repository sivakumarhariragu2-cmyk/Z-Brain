from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.knowledge_debt import (
    DebtAssignRequest,
    DebtCategory,
    DebtRecalculateRequest,
    DebtRemediationRequest,
    DebtSeverity,
    DebtSnapshotResponse,
    DebtStatus,
    KnowledgeDebtItemResponse,
    KnowledgeDebtListResponse,
    KnowledgeDebtSummaryResponse,
)
from app.services import knowledge_debt as debt_service

router = APIRouter(prefix="/orgs/{org_id}/knowledge-debt", tags=["knowledge-debt"])


@router.get("/summary", response_model=KnowledgeDebtSummaryResponse)
def get_summary(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtSummaryResponse:
    with rls_session(user) as db:
        return debt_service.get_debt_summary(db, user, org_id)


@router.get("/trends", response_model=List[DebtSnapshotResponse])
def get_trends(
    org_id: UUID,
    limit: int = Query(default=30, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[DebtSnapshotResponse]:
    with rls_session(user) as db:
        return debt_service.list_debt_snapshots(db, user, org_id, limit=limit)


@router.post("/recalculate", response_model=KnowledgeDebtSummaryResponse)
def recalculate(
    org_id: UUID,
    payload: DebtRecalculateRequest = DebtRecalculateRequest(),
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtSummaryResponse:
    with rls_session(user) as db:
        return debt_service.recalculate_debt(db, user, org_id, payload)


@router.get("/items", response_model=KnowledgeDebtListResponse)
def list_items(
    org_id: UUID,
    category: Optional[DebtCategory] = Query(default=None),
    severity: Optional[DebtSeverity] = Query(default=None),
    status_filter: Optional[DebtStatus] = Query(default=None, alias="status"),
    document_id: Optional[UUID] = Query(default=None),
    subject: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtListResponse:
    with rls_session(user) as db:
        return debt_service.list_debt_items(
            db,
            user,
            org_id,
            category=category,
            severity=severity,
            status_filter=status_filter,
            document_id=document_id,
            subject=subject,
            search=search,
            limit=limit,
            offset=offset,
        )


@router.get("/items/{debt_id}", response_model=KnowledgeDebtItemResponse)
def get_item(
    org_id: UUID,
    debt_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtItemResponse:
    with rls_session(user) as db:
        return debt_service.get_debt_item(db, user, org_id, debt_id)


@router.post("/items/{debt_id}/assign", response_model=KnowledgeDebtItemResponse)
def assign_item(
    org_id: UUID,
    debt_id: UUID,
    payload: DebtAssignRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtItemResponse:
    with rls_session(user) as db:
        return debt_service.assign_debt_item(db, user, org_id, debt_id, payload)


@router.post("/items/{debt_id}/remediate", response_model=KnowledgeDebtItemResponse)
def remediate_item(
    org_id: UUID,
    debt_id: UUID,
    payload: DebtRemediationRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeDebtItemResponse:
    with rls_session(user) as db:
        return debt_service.update_debt_remediation(db, user, org_id, debt_id, payload)
