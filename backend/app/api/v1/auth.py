from fastapi import APIRouter, Depends

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.auth import ProfileUpdateRequest, UserProfileResponse
from app.services import orgs as org_service

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/me", response_model=UserProfileResponse)
def get_me(user: AuthenticatedUser = Depends(get_current_user)) -> UserProfileResponse:
    with rls_session(user) as db:
        return org_service.ensure_profile(db, user)


@router.patch("/me", response_model=UserProfileResponse)
def update_me(
    payload: ProfileUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> UserProfileResponse:
    with rls_session(user) as db:
        return org_service.update_profile(db, user, payload)
