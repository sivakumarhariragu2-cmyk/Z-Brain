import json
from typing import List
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.auth import ProfileUpdateRequest, UserProfileResponse
from app.schemas.orgs import (
    AuditLogResponse,
    MemberResponse,
    MemberRole,
    MemberRoleUpdateRequest,
    OrgCreateRequest,
    OrgResponse,
    OrgUpdateRequest,
)


def ensure_profile(db: Session, user: AuthenticatedUser) -> UserProfileResponse:
    db.execute(
        text(
            """
            INSERT INTO public.profiles (id, email, full_name)
            VALUES (:id, :email, :full_name)
            ON CONFLICT (id) DO NOTHING
            """
        ),
        {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name or user.email.split("@")[0],
        },
    )
    row = (
        db.execute(
            text(
                """
                SELECT id, email, full_name, created_at, updated_at
                FROM public.profiles
                WHERE id = :id
                """
            ),
            {"id": str(user.id)},
        )
        .mappings()
        .one()
    )
    return UserProfileResponse(**row)


def update_profile(db: Session, user: AuthenticatedUser, payload: ProfileUpdateRequest) -> UserProfileResponse:
    ensure_profile(db, user)
    row = (
        db.execute(
            text(
                """
                UPDATE public.profiles
                SET full_name = :full_name
                WHERE id = :id
                RETURNING id, email, full_name, created_at, updated_at
                """
            ),
            {"id": str(user.id), "full_name": payload.full_name.strip()},
        )
        .mappings()
        .one()
    )
    return UserProfileResponse(**row)


def list_user_orgs(db: Session, user: AuthenticatedUser) -> List[OrgResponse]:
    rows = (
        db.execute(
            text(
                """
                SELECT o.id, o.name, o.slug, o.description, m.role, o.created_at, o.updated_at
                FROM public.organizations o
                JOIN public.organization_members m ON m.org_id = o.id
                WHERE m.user_id = :user_id
                ORDER BY o.created_at DESC
                """
            ),
            {"user_id": str(user.id)},
        )
        .mappings()
        .all()
    )
    return [OrgResponse(**r) for r in rows]


def create_organization(db: Session, user: AuthenticatedUser, payload: OrgCreateRequest) -> OrgResponse:
    ensure_profile(db, user)
    org_id = uuid4()
    try:
        # Insert without RETURNING so organizations_select RLS does not fire before owner membership exists.
        db.execute(
            text(
                """
                INSERT INTO public.organizations (id, name, slug, description)
                VALUES (:id, :name, :slug, :description)
                """
            ),
            {
                "id": str(org_id),
                "name": payload.name.strip(),
                "slug": payload.slug,
                "description": payload.description.strip() if payload.description else None,
            },
        )
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Organization slug '{payload.slug}' is already in use.",
        ) from exc

    db.execute(
        text(
            """
            INSERT INTO public.organization_members (org_id, user_id, role)
            VALUES (:org_id, :user_id, 'owner')
            """
        ),
        {"org_id": str(org_id), "user_id": str(user.id)},
    )

    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'organization_created', 'other', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(org_id),
            "metadata": json.dumps({"name": payload.name.strip(), "slug": payload.slug}),
        },
    )

    row = (
        db.execute(
            text(
                """
                SELECT o.id, o.name, o.slug, o.description, m.role, o.created_at, o.updated_at
                FROM public.organizations o
                JOIN public.organization_members m ON m.org_id = o.id
                WHERE o.id = :org_id AND m.user_id = :user_id
                """
            ),
            {"org_id": str(org_id), "user_id": str(user.id)},
        )
        .mappings()
        .one()
    )
    return OrgResponse(**row)


def get_organization(db: Session, user: AuthenticatedUser, org_id: UUID) -> OrgResponse:
    row = (
        db.execute(
            text(
                """
                SELECT o.id, o.name, o.slug, o.description, m.role, o.created_at, o.updated_at
                FROM public.organizations o
                JOIN public.organization_members m ON m.org_id = o.id
                WHERE o.id = :org_id AND m.user_id = :user_id
                """
            ),
            {"org_id": str(org_id), "user_id": str(user.id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organization not found.")
    return OrgResponse(**row)


def _require_admin_or_owner(db: Session, org_id: UUID) -> None:
    allowed = db.execute(
        text("SELECT public.has_org_role(:org_id, 'owner', 'admin')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners or admins can perform this action.",
        )


def update_organization(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: OrgUpdateRequest
) -> OrgResponse:
    get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)

    row = (
        db.execute(
            text(
                """
                UPDATE public.organizations
                SET name = COALESCE(:name, name),
                    description = COALESCE(:description, description)
                WHERE id = :org_id
                RETURNING id, name, slug, description, created_at, updated_at
                """
            ),
            {
                "org_id": str(org_id),
                "name": payload.name.strip() if payload.name is not None else None,
                "description": payload.description.strip() if payload.description is not None else None,
            },
        )
        .mappings()
        .one()
    )
    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'organization_updated', 'other', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(org_id),
            "metadata": json.dumps(payload.model_dump(exclude_none=True)),
        },
    )
    role = db.execute(
        text("SELECT public.org_role(:org_id)"),
        {"org_id": str(org_id)},
    ).scalar()
    return OrgResponse(**row, role=role)


def list_members(db: Session, user: AuthenticatedUser, org_id: UUID) -> List[MemberResponse]:
    get_organization(db, user, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT m.id, m.org_id, m.user_id, p.email, p.full_name, m.role, m.created_at
                FROM public.organization_members m
                JOIN public.profiles p ON p.id = m.user_id
                WHERE m.org_id = :org_id
                ORDER BY m.created_at ASC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return [MemberResponse(**r) for r in rows]


def update_member_role(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    member_id: UUID,
    payload: MemberRoleUpdateRequest,
) -> MemberResponse:
    get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)

    existing = (
        db.execute(
            text(
                """
                SELECT id, user_id, role
                FROM public.organization_members
                WHERE id = :member_id AND org_id = :org_id
                """
            ),
            {"member_id": str(member_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")

    if existing["role"] == "owner" and payload.role != MemberRole.owner:
        owner_count = db.execute(
            text(
                """
                SELECT count(*)
                FROM public.organization_members
                WHERE org_id = :org_id AND role = 'owner'
                """
            ),
            {"org_id": str(org_id)},
        ).scalar()
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot demote the last owner of an organization.",
            )

    db.execute(
        text(
            """
            UPDATE public.organization_members
            SET role = CAST(:role AS public.member_role)
            WHERE id = :member_id AND org_id = :org_id
            """
        ),
        {"role": payload.role.value, "member_id": str(member_id), "org_id": str(org_id)},
    )

    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'member_role_updated', 'organization_member', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(member_id),
            "metadata": json.dumps({"old_role": existing["role"], "new_role": payload.role.value}),
        },
    )

    row = (
        db.execute(
            text(
                """
                SELECT m.id, m.org_id, m.user_id, p.email, p.full_name, m.role, m.created_at
                FROM public.organization_members m
                JOIN public.profiles p ON p.id = m.user_id
                WHERE m.id = :member_id
                """
            ),
            {"member_id": str(member_id)},
        )
        .mappings()
        .one()
    )
    return MemberResponse(**row)


def remove_member(db: Session, user: AuthenticatedUser, org_id: UUID, member_id: UUID) -> None:
    get_organization(db, user, org_id)
    _require_admin_or_owner(db, org_id)

    existing = (
        db.execute(
            text(
                """
                SELECT id, user_id, role
                FROM public.organization_members
                WHERE id = :member_id AND org_id = :org_id
                """
            ),
            {"member_id": str(member_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not existing:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Member not found.")

    if existing["role"] == "owner":
        owner_count = db.execute(
            text(
                """
                SELECT count(*)
                FROM public.organization_members
                WHERE org_id = :org_id AND role = 'owner'
                """
            ),
            {"org_id": str(org_id)},
        ).scalar()
        if owner_count <= 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Cannot remove the last owner of an organization.",
            )

    db.execute(
        text("DELETE FROM public.organization_members WHERE id = :member_id AND org_id = :org_id"),
        {"member_id": str(member_id), "org_id": str(org_id)},
    )
    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata)
            VALUES (:org_id, :actor_id, 'member_removed', 'organization_member', :entity_id, CAST(:metadata AS jsonb))
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(member_id),
            "metadata": json.dumps({"removed_user_id": str(existing["user_id"]), "role": existing["role"]}),
        },
    )


def list_audit_logs(db: Session, user: AuthenticatedUser, org_id: UUID, limit: int = 50) -> List[AuditLogResponse]:
    get_organization(db, user, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT a.id, a.org_id, a.actor_id, p.email AS actor_email,
                       a.action, a.entity_type, a.entity_id, a.metadata, a.created_at
                FROM public.audit_logs a
                LEFT JOIN public.profiles p ON p.id = a.actor_id
                WHERE a.org_id = :org_id
                ORDER BY a.created_at DESC
                LIMIT :limit
                """
            ),
            {"org_id": str(org_id), "limit": min(max(limit, 1), 200)},
        )
        .mappings()
        .all()
    )
    return [AuditLogResponse(**r) for r in rows]
