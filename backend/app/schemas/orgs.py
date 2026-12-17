from datetime import datetime
from enum import Enum
from typing import Any, Dict, Optional
from uuid import UUID
from pydantic import BaseModel, Field, field_validator
import re


class MemberRole(str, Enum):
    owner = "owner"
    admin = "admin"
    editor = "editor"
    reviewer = "reviewer"
    viewer = "viewer"


_SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


class OrgCreateRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    slug: str = Field(..., min_length=2, max_length=80)
    description: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("slug")
    @classmethod
    def validate_slug(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _SLUG_RE.match(cleaned):
            raise ValueError("Slug must contain lowercase letters, numbers, and single hyphens only.")
        return cleaned


class OrgUpdateRequest(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)


class OrgResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    description: Optional[str] = None
    role: Optional[MemberRole] = None
    created_at: datetime
    updated_at: datetime


class MemberResponse(BaseModel):
    id: UUID
    org_id: UUID
    user_id: UUID
    email: str
    full_name: Optional[str] = None
    role: MemberRole
    created_at: datetime


class MemberRoleUpdateRequest(BaseModel):
    role: MemberRole


class InvitationCreateRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320)
    role: MemberRole = MemberRole.viewer

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if "@" not in cleaned or cleaned.startswith("@") or cleaned.endswith("@"):
            raise ValueError("Valid email address is required.")
        return cleaned


class InvitationResponse(BaseModel):
    id: UUID
    org_id: UUID
    org_name: Optional[str] = None
    email: str
    role: MemberRole
    status: str
    invited_by: Optional[UUID] = None
    expires_at: datetime
    accepted_at: Optional[datetime] = None
    created_at: datetime
    invite_url: Optional[str] = None


class InvitationAcceptRequest(BaseModel):
    token: str = Field(..., min_length=16, max_length=256)


class AuditLogResponse(BaseModel):
    id: UUID
    org_id: UUID
    actor_id: Optional[UUID] = None
    actor_email: Optional[str] = None
    action: str
    entity_type: str
    entity_id: Optional[UUID] = None
    metadata: Dict[str, Any] = {}
    created_at: datetime
