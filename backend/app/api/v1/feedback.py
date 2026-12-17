from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.feedback import (
    FeedbackAnalyticsResponse,
    FeedbackApproveCorrectionRequest,
    FeedbackAssignRequest,
    FeedbackCreateRequest,
    FeedbackItemResponse,
    FeedbackReviewRequest,
)
from app.services import feedback as fb_service

router = APIRouter(prefix="/orgs/{org_id}/feedback", tags=["human-feedback"])


@router.get("", response_model=List[FeedbackItemResponse])
def list_feedback(
    org_id: UUID,
    status_filter: Optional[str] = Query(default=None, alias="status"),
    target_type: Optional[str] = Query(default=None),
    search: Optional[str] = Query(default=None),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[FeedbackItemResponse]:
    with rls_session(user) as db:
        return fb_service.list_feedback(
            db, user, org_id, status_filter=status_filter, target_type=target_type, search=search
        )


@router.get("/analytics", response_model=FeedbackAnalyticsResponse)
def get_analytics(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> FeedbackAnalyticsResponse:
    with rls_session(user) as db:
        return fb_service.get_feedback_analytics(db, user, org_id)


@router.post("", response_model=FeedbackItemResponse, status_code=status.HTTP_201_CREATED)
def create_feedback(
    org_id: UUID,
    payload: FeedbackCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> FeedbackItemResponse:
    with rls_session(user) as db:
        return fb_service.create_feedback(db, user, org_id, payload)


@router.post("/{feedback_id}/assign", response_model=FeedbackItemResponse)
def assign_feedback(
    org_id: UUID,
    feedback_id: UUID,
    payload: FeedbackAssignRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> FeedbackItemResponse:
    with rls_session(user) as db:
        return fb_service.assign_feedback(db, user, org_id, feedback_id, payload)


@router.post("/{feedback_id}/review", response_model=FeedbackItemResponse)
def review_feedback(
    org_id: UUID,
    feedback_id: UUID,
    payload: FeedbackReviewRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> FeedbackItemResponse:
    with rls_session(user) as db:
        return fb_service.review_feedback(db, user, org_id, feedback_id, payload)


@router.post("/{feedback_id}/approve-correction", response_model=FeedbackItemResponse)
def approve_correction(
    org_id: UUID,
    feedback_id: UUID,
    payload: FeedbackApproveCorrectionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> FeedbackItemResponse:
    with rls_session(user) as db:
        return fb_service.approve_correction(db, user, org_id, feedback_id, payload)
