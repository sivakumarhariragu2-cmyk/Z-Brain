import hashlib
import json
import secrets
from datetime import datetime, timezone
from typing import List
from uuid import UUID

import httpx
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser
from app.db.session import privileged_session
from app.schemas.orgs import InvitationCreateRequest, InvitationResponse, OrgResponse
from app.services.orgs import _require_admin_or_owner, ensure_profile, get_organization


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _send_supabase_auth_invite(email: str, invite_url: str) -> None:
    """Best-effort Auth Admin invite for not-yet-registered users. Never leaks user existence."""
    if not settings.SUPABASE_URL or not settings.SUPABASE_SERVICE_ROLE_KEY:
        return
    url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/invite"
    headers = {
        "apikey": settings.SUPABASE_SERVICE_ROLE_KEY,
        "Authorization": f"Bearer {settings.SUPABASE_SERVICE_ROLE_KEY}",
        "Content-Type": "application/json",
    }
    try:
        httpx.post(
            url,
            headers=headers,
            json={"email": email, "redirect_to": invite_url},
            timeout=10.0,
        )
    except httpx.HTTPError:
        pass


def create_invitation(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    payload: InvitationCreateRequest,
) -> InvitationResponse:
    org = get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)

    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    invite_url = f"{settings.APP_FRONTEND_URL.rstrip('/')}/accept-invite?token={raw_token}"

    try:
        row = (
            db.execute(
                text(
                    """
                    INSERT INTO public.organization_invitations (
                        org_id, email, role, token_hash, invited_by
                    )
                    VALUES (
                        :org_id, :email, CAST(:role AS public.member_role), :token_hash, :invited_by
                    )
                    RETURNING id, org_id, email, role, status, invited_by, expires_at, accepted_at, created_at
                    """
                ),
                {
                    "org_id": str(org_id),
                    "email": payload.email,
                    "role": payload.role.value,
                    "token_hash": token_hash,
                    "invited_by": str(user.id),
                },
            )
            .mappings()
            .one()
        )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"A pending invitation already exists for {payload.email}.",
        ) from exc

    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'member_invited', 'organization_member', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(row["id"]),
            "metadata": json.dumps({"email": payload.email, "role": payload.role.value}),
        },
    )

    _send_supabase_auth_invite(payload.email, invite_url)

    return InvitationResponse(**row, org_name=org.name, invite_url=invite_url)


def list_org_invitations(db: Session, user: AuthenticatedUser, org_id: UUID) -> List[InvitationResponse]:
    org = get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT id, org_id, email, role, status, invited_by, expires_at, accepted_at, created_at
                FROM public.organization_invitations
                WHERE org_id = :org_id
                ORDER BY created_at DESC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return [InvitationResponse(**r, org_name=org.name) for r in rows]


def list_my_pending_invitations(db: Session, user: AuthenticatedUser) -> List[InvitationResponse]:
    rows = (
        db.execute(
            text(
                """
                SELECT i.id, i.org_id, o.name AS org_name, i.email, i.role, i.status,
                       i.invited_by, i.expires_at, i.accepted_at, i.created_at
                FROM public.organization_invitations i
                LEFT JOIN public.organizations o ON o.id = i.org_id
                WHERE i.status = 'pending'
                  AND i.expires_at > now()
                  AND lower(i.email) = lower(:email)
                ORDER BY i.created_at DESC
                """
            ),
            {"email": user.email},
        )
        .mappings()
        .all()
    )
    return [InvitationResponse(**r) for r in rows]


def revoke_invitation(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    invitation_id: UUID,
) -> None:
    get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)
    updated = (
        db.execute(
            text(
                """
                UPDATE public.organization_invitations
                SET status = 'revoked'
                WHERE id = :id AND org_id = :org_id AND status = 'pending'
                RETURNING id, email
                """
            ),
            {"id": str(invitation_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not updated:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Pending invitation not found.",
        )
    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'invitation_revoked', 'organization_member', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(invitation_id),
            "metadata": json.dumps({"email": updated["email"]}),
        },
    )


def accept_invitation_by_token(user: AuthenticatedUser, raw_token: str) -> OrgResponse:
    """Validate token, expiry, and exact email match before granting org membership."""
    token_hash = _hash_token(raw_token.strip())
    now = datetime.now(timezone.utc)

    with privileged_session() as db:
        inv = (
            db.execute(
                text(
                    """
                    SELECT id, org_id, email, role, status, expires_at
                    FROM public.organization_invitations
                    WHERE token_hash = :token_hash
                    FOR UPDATE
                    """
                ),
                {"token_hash": token_hash},
            )
            .mappings()
            .first()
        )
        if not inv:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Invitation token is invalid.",
            )
        if inv["status"] != "pending":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invitation is no longer active (status: {inv['status']}).",
            )
        if inv["expires_at"] <= now:
            db.execute(
                text("UPDATE public.organization_invitations SET status = 'expired' WHERE id = :id"),
                {"id": str(inv["id"])},
            )
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invitation has expired.",
            )
        if inv["email"].strip().lower() != user.email.strip().lower():
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="This invitation was issued for a different email address.",
            )

        ensure_profile(db, user)
        db.execute(
            text(
                """
                INSERT INTO public.organization_members (org_id, user_id, role)
                VALUES (:org_id, :user_id, CAST(:role AS public.member_role))
                ON CONFLICT (org_id, user_id) DO NOTHING
                """
            ),
            {"org_id": str(inv["org_id"]), "user_id": str(user.id), "role": inv["role"]},
        )
        db.execute(
            text(
                """
                UPDATE public.organization_invitations
                SET status = 'accepted', accepted_by = :user_id, accepted_at = now()
                WHERE id = :id
                """
            ),
            {"id": str(inv["id"]), "user_id": str(user.id)},
        )
        db.execute(
            text(
                """
                INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
                VALUES (:org_id, :actor_id, 'member_joined', 'organization_member', :entity_id, CAST(:metadata AS jsonb))
                """
            ),
            {
                "org_id": str(inv["org_id"]),
                "actor_id": str(user.id),
                "entity_id": str(inv["id"]),
                "metadata": json.dumps({"email": user.email, "role": inv["role"]}),
            },
        )
        org_row = (
            db.execute(
                text(
                    """
                    SELECT o.id, o.name, o.slug, o.description, m.role, o.created_at, o.updated_at
                    FROM public.organizations o
                    JOIN public.organization_members m ON m.org_id = o.id
                    WHERE o.id = :org_id AND m.user_id = :user_id
                    """
                ),
                {"org_id": str(inv["org_id"]), "user_id": str(user.id)},
            )
            .mappings()
            .one()
        )
        return OrgResponse(**org_row)
