from typing import List
from uuid import UUID

from fastapi import APIRouter, Depends, Query, status

from app.core.security import AuthenticatedUser, get_current_user
from app.db.session import rls_session
from app.schemas.orgs import (
    AuditLogResponse,
    InvitationCreateRequest,
    InvitationResponse,
    MemberResponse,
    MemberRoleUpdateRequest,
    OrgCreateRequest,
    OrgResponse,
    OrgUpdateRequest,
)
from app.services import invitations as invitation_service
from app.services import orgs as org_service

router = APIRouter(prefix="/orgs", tags=["organizations"])


@router.get("", response_model=List[OrgResponse])
def list_orgs(user: AuthenticatedUser = Depends(get_current_user)) -> List[OrgResponse]:
    with rls_session(user) as db:
        return org_service.list_user_orgs(db, user)


@router.post("", response_model=OrgResponse, status_code=status.HTTP_201_CREATED)
def create_org(
    payload: OrgCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> OrgResponse:
    with rls_session(user) as db:
        return org_service.create_organization(db, user, payload)


@router.get("/{org_id}", response_model=OrgResponse)
def get_org(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> OrgResponse:
    with rls_session(user) as db:
        return org_service.get_organization(db, user, org_id)


@router.patch("/{org_id}", response_model=OrgResponse)
def update_org(
    org_id: UUID,
    payload: OrgUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> OrgResponse:
    with rls_session(user) as db:
        return org_service.update_organization(db, user, org_id, payload)


@router.get("/{org_id}/members", response_model=List[MemberResponse])
def list_members(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[MemberResponse]:
    with rls_session(user) as db:
        return org_service.list_members(db, user, org_id)


@router.patch("/{org_id}/members/{member_id}", response_model=MemberResponse)
def update_member_role(
    org_id: UUID,
    member_id: UUID,
    payload: MemberRoleUpdateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> MemberResponse:
    with rls_session(user) as db:
        return org_service.update_member_role(db, user, org_id, member_id, payload)


@router.delete("/{org_id}/members/{member_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(
    org_id: UUID,
    member_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    with rls_session(user) as db:
        org_service.remove_member(db, user, org_id, member_id)


@router.get("/{org_id}/invitations", response_model=List[InvitationResponse])
def list_invitations(
    org_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[InvitationResponse]:
    with rls_session(user) as db:
        return invitation_service.list_org_invitations(db, user, org_id)


@router.post("/{org_id}/invitations", response_model=InvitationResponse, status_code=status.HTTP_201_CREATED)
def create_invitation(
    org_id: UUID,
    payload: InvitationCreateRequest,
    user: AuthenticatedUser = Depends(get_current_user),
) -> InvitationResponse:
    with rls_session(user) as db:
        return invitation_service.create_invitation(db, user, org_id, payload)


@router.delete("/{org_id}/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(
    org_id: UUID,
    invitation_id: UUID,
    user: AuthenticatedUser = Depends(get_current_user),
) -> None:
    with rls_session(user) as db:
        invitation_service.revoke_invitation(db, user, org_id, invitation_id)


@router.get("/{org_id}/audit-logs", response_model=List[AuditLogResponse])
def list_audit_logs(
    org_id: UUID,
    limit: int = Query(default=50, ge=1, le=200),
    user: AuthenticatedUser = Depends(get_current_user),
) -> List[AuditLogResponse]:
    with rls_session(user) as db:
        return org_service.list_audit_logs(db, user, org_id, limit=limit)
