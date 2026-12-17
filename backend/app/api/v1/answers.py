from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.answers import AskQuestionRequest, KnowledgeAnswerResponse
from app.services import answers as answer_service

router = APIRouter(prefix="/orgs/{org_id}/answers", tags=["answers"])


@router.get("", response_model=List[KnowledgeAnswerResponse])
def list_answers(
    org_id: UUID,
    limit: int = Query(default=25, ge=1, le=100),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[KnowledgeAnswerResponse]:
    with rls_session(user) as db:
        return answer_service.list_query_history(db, user, org_id, limit=limit)


@router.post("/ask", response_model=KnowledgeAnswerResponse)
def ask_question(
    org_id: UUID,
    payload: AskQuestionRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> KnowledgeAnswerResponse:
    with rls_session(user) as db:
        return answer_service.ask_question(db, user, org_id, payload)
