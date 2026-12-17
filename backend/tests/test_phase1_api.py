import os
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.core.config import settings
from app.core.security import AuthenticatedUser, decode_and_verify_jwt, get_current_user, serialize_jwt_claims
from app.db.session import _engine, rls_session
from app.main import app
from app.schemas.orgs import OrgCreateRequest
from app.services import orgs as org_service

client = TestClient(app)


def test_health_check():
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["phase"] >= 1


def test_unauthenticated_endpoints_rejected():
    for method, path in [
        ("GET", "/api/v1/auth/me"),
        ("GET", "/api/v1/orgs"),
        ("POST", "/api/v1/orgs"),
        ("GET", "/api/v1/invitations/mine"),
        ("POST", "/api/v1/invitations/accept"),
    ]:
        resp = client.request(method, path)
        assert resp.status_code == 401, f"{method} {path} should return 401"


def test_jwt_requires_both_sub_and_email(monkeypatch):
    def fake_auth_lookup(token: str):
        return {"sub": str(uuid4()), "email": None}

    monkeypatch.setattr("app.core.security._verify_via_supabase_auth", fake_auth_lookup)
    token = jwt.encode({"sub": str(uuid4())}, "secret", algorithm="HS256")
    with pytest.raises(Exception) as exc_info:
        decode_and_verify_jwt(token)
    assert "401" in str(exc_info.value) or "sub and email" in str(exc_info.value)


def test_jwt_valid_sub_and_email(monkeypatch):
    uid = str(uuid4())

    def fake_auth_lookup(token: str):
        return {
            "sub": uid,
            "email": "alice@example.com",
            "user_metadata": {"full_name": "Alice"},
            "role": "authenticated",
        }

    monkeypatch.setattr("app.core.security._verify_via_supabase_auth", fake_auth_lookup)
    token = jwt.encode({"sub": uid, "email": "alice@example.com"}, "secret", algorithm="HS256")
    user = decode_and_verify_jwt(token)
    assert str(user.id) == uid
    assert user.email == "alice@example.com"
    assert user.full_name == "Alice"


def test_org_create_validation_rejects_bad_slug():
    fake_user = AuthenticatedUser(id=uuid4(), email="alice@example.com", full_name="Alice")
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        resp = client.post(
            "/api/v1/orgs",
            json={"name": "Acme Corp", "slug": "INVALID SLUG!"},
        )
        assert resp.status_code == 422
    finally:
        app.dependency_overrides.clear()


def test_invitation_validation_rejects_bad_email():
    fake_user = AuthenticatedUser(id=uuid4(), email="alice@example.com", full_name="Alice")
    app.dependency_overrides[get_current_user] = lambda: fake_user
    try:
        resp = client.post(
            f"/api/v1/orgs/{uuid4()}/invitations",
            json={"email": "not-an-email", "role": "editor"},
        )
        assert resp.status_code == 422
    finally:
        app.dependency_overrides.clear()


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_rls_context_and_cross_org_isolation_live_readonly():
    """Verify real PostgreSQL RLS session variables and cross-org isolation without writing rows."""
    synthetic_user = AuthenticatedUser(
        id=uuid4(),
        email="rls-probe@example.com",
        full_name="RLS Probe",
    )
    random_org_id = uuid4()
    with rls_session(synthetic_user) as db:
        current_uid = db.execute(text("SELECT public.current_user_id()")).scalar()
        assert str(current_uid) == str(synthetic_user.id)

        jwt_email = db.execute(text("SELECT current_setting('request.jwt.claim.email', true)")).scalar()
        assert jwt_email == "rls-probe@example.com"

        is_member = db.execute(
            text("SELECT public.is_org_member(:org_id)"),
            {"org_id": str(random_org_id)},
        ).scalar()
        assert is_member is False

        visible_orgs = db.execute(text("SELECT count(*) FROM public.organizations")).scalar()
        assert visible_orgs == 0

        visible_audit = db.execute(text("SELECT count(*) FROM public.audit_logs")).scalar()
        assert visible_audit == 0


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_org_bootstrap_rbac_and_cross_org_rls_rollback():
    """Verify org creation, owner bootstrap, audit logging, and cross-org RLS isolation inside a rolled-back tx."""
    from sqlalchemy.orm import Session

    user_a = AuthenticatedUser(id=uuid4(), email="alpha-owner@example.com", full_name="Alpha Owner")
    user_b = AuthenticatedUser(id=uuid4(), email="beta-user@example.com", full_name="Beta User")

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            # Create synthetic auth.users rows inside the rolled-back tx (triggers handle_new_user)
            for u in (user_a, user_b):
                db.execute(
                    text(
                        "INSERT INTO auth.users (id, email, raw_user_meta_data) "
                        "VALUES (:id, :email, CAST(:meta AS jsonb))"
                    ),
                    {"id": str(u.id), "email": u.email, "meta": f'{{"full_name": "{u.full_name}"}}'},
                )

            # Act as User A under PostgreSQL RLS
            db.execute(text("SET LOCAL ROLE authenticated"))
            db.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true)"), {"sub": str(user_a.id)})
            db.execute(text("SELECT set_config('request.jwt.claim.email', :email, true)"), {"email": user_a.email})
            db.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": serialize_jwt_claims(user_a)})

            org_a = org_service.create_organization(
                db, user_a, OrgCreateRequest(name="Alpha Test Org", slug=f"alpha-{uuid4().hex[:8]}")
            )
            assert org_a.role.value == "owner"

            members = org_service.list_members(db, user_a, org_a.id)
            assert len(members) == 1
            assert members[0].user_id == user_a.id
            assert members[0].role.value == "owner"

            logs = org_service.list_audit_logs(db, user_a, org_a.id)
            assert any(l.action == "organization_created" for l in logs)

            # Switch to User B under PostgreSQL RLS and confirm zero cross-org visibility
            db.execute(text("SELECT set_config('request.jwt.claim.sub', :sub, true)"), {"sub": str(user_b.id)})
            db.execute(text("SELECT set_config('request.jwt.claim.email', :email, true)"), {"email": user_b.email})
            db.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": serialize_jwt_claims(user_b)})

            assert org_service.list_user_orgs(db, user_b) == []
            with pytest.raises(Exception) as exc_info:
                org_service.get_organization(db, user_b, org_a.id)
            assert "404" in str(exc_info.value)
        finally:
            db.close()
            tx.rollback()
