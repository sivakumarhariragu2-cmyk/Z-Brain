from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.gap_interviews import (
    GapCategory,
    GapInterviewMetricsResponse,
    GapListResponse,
    GapSeverity,
    GapStatus,
    InterviewCreateRequest,
    InterviewDetailResponse,
    InterviewStatus,
    InterviewUpdateRequest,
    KnowledgeGapResponse,
    QuestionCreateRequest,
    QuestionStatusRequest,
    ResponseCreateRequest,
)
from app.services import gap_interviews as gi_service

router = APIRouter(prefix="/orgs/{org_id}/gap-interviews", tags=["gap-interviews"])


@router.get("/metrics", response_model=GapInterviewMetricsResponse)
def get_metrics(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> GapInterviewMetricsResponse:
    with rls_session(user) as db:
        return gi_service.get_metrics(db, user, org_id)


@router.get("/gaps", response_model=GapListResponse)
def list_gaps(
    org_id: UUID,
    category: Optional[GapCategory] = Query(default=None),
    severity: Optional[GapSeverity] = Query(default=None),
    status_filter: Optional[GapStatus] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    user: AuthenticatedUser = Depends(get_current_user),
) -> GapListResponse:
    with rls_session(user) as db:
        return gi_service.list_gaps(
            db, user, org_id, category=category, severity=severity, status_filter=status_filter, search=search, limit=limit, offset=offset
        )


@router.post("/gaps/refresh", response_model=GapListResponse)
def refresh_gaps(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> GapListResponse:
    with rls_session(user) as db:
        return gi_service.refresh_gaps(db, user, org_id)


@router.post("/gaps/{gap_id}/resolve", response_model=KnowledgeGapResponse)
def resolve_gap(
    org_id: UUID,
    gap_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeGapResponse:
    with rls_session(user) as db:
        return gi_service.resolve_gap(db, user, org_id, gap_id)


@router.get("", response_model=List[InterviewDetailResponse])
def list_interviews(
    org_id: UUID,
    status_filter: Optional[InterviewStatus] = Query(default=None, alias="status"),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[InterviewDetailResponse]:
    with rls_session(user) as db:
        return gi_service.list_interviews(db, user, org_id, status_filter=status_filter)


@router.post("", response_model=InterviewDetailResponse, status_code=status.HTTP_201_CREATED)
def create_interview(
    org_id: UUID,
    payload: InterviewCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.create_interview(db, user, org_id, payload)


@router.get("/{interview_id}", response_model=InterviewDetailResponse)
def get_interview(
    org_id: UUID,
    interview_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.get_interview_detail(db, user, org_id, interview_id)


@router.patch("/{interview_id}", response_model=InterviewDetailResponse)
def update_interview(
    org_id: UUID,
    interview_id: UUID,
    payload: InterviewUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.update_interview(db, user, org_id, interview_id, payload)


@router.post("/{interview_id}/questions", response_model=InterviewDetailResponse, status_code=status.HTTP_201_CREATED)
def add_question(
    org_id: UUID,
    interview_id: UUID,
    payload: QuestionCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.add_question(db, user, org_id, interview_id, payload)


@router.post("/{interview_id}/questions/generate", response_model=InterviewDetailResponse)
def generate_questions(
    org_id: UUID,
    interview_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.generate_ai_questions(db, user, org_id, interview_id)


@router.patch("/questions/{question_id}/status", response_model=InterviewDetailResponse)
def set_question_status(
    org_id: UUID,
    question_id: UUID,
    payload: QuestionStatusRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.update_question_status(db, user, org_id, question_id, payload)


@router.post("/questions/{question_id}/responses", response_model=InterviewDetailResponse, status_code=status.HTTP_201_CREATED)
def save_response(
    org_id: UUID,
    question_id: UUID,
    payload: ResponseCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.save_response(db, user, org_id, question_id, payload)


@router.post("/{interview_id}/extract-claims", response_model=InterviewDetailResponse)
def extract_claims(
    org_id: UUID,
    interview_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.extract_candidate_claims(db, user, org_id, interview_id)


@router.post("/{interview_id}/candidates/{candidate_id}/approve", response_model=InterviewDetailResponse)
def approve_candidate(
    org_id: UUID,
    interview_id: UUID,
    candidate_id: str,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InterviewDetailResponse:
    with rls_session(user) as db:
        return gi_service.approve_candidate_claim(db, user, org_id, interview_id, candidate_id)
