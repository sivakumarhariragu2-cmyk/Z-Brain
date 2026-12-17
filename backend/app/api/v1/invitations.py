from typing import List

from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.orgs import InvitationAcceptRequest, InvitationResponse, OrgResponse
from app.services import invitations as invitation_service

router = APIRouter(prefix="/invitations", tags=["invitations"])


@router.get("/mine", response_model=List[InvitationResponse])
def list_my_invitations(
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[InvitationResponse]:
    with rls_session(user) as db:
        return invitation_service.list_my_pending_invitations(db, user)


@router.post("/accept", response_model=OrgResponse)
def accept_invitation(
    payload: InvitationAcceptRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> OrgResponse:
    return invitation_service.accept_invitation_by_token(user, payload.token)
