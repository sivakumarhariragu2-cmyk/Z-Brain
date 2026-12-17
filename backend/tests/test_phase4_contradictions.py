from datetime import date
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.contradictions import (
    ContradictionReviewRequest,
    ContradictionType,
    ReviewDecision,
)
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import contradictions as contradiction_service
from app.services import documents as doc_service
from app.services import orgs as org_service
from app.services.contradictions import _evaluate_deterministic_pair

client = TestClient(app)


def test_deterministic_four_contradiction_types():
    # 1. Numerical
    res_num = _evaluate_deterministic_pair(
        {"subject": "Refund", "predicate": "refund_window", "value": "7", "unit": "days", "condition_scope": "standard"},
        {"subject": "Refund", "predicate": "refund_window", "value": "14", "unit": "days", "condition_scope": "standard"},
    )
    assert res_num is not None and res_num[0] == ContradictionType.numerical

    # 2. Temporal
    res_tmp = _evaluate_deterministic_pair(
        {"subject": "Q3 Freeze", "predicate": "effective_date", "value": "active", "effective_date": date(2025, 6, 1)},
        {"subject": "Q3 Freeze", "predicate": "effective_date", "value": "active", "effective_date": date(2025, 7, 1)},
    )
    assert res_tmp is not None and res_tmp[0] == ContradictionType.temporal

    # 3. Authority
    res_auth = _evaluate_deterministic_pair(
        {"subject": "Cloud Spend", "predicate": "approval_authority", "value": "VP Finance"},
        {"subject": "Cloud Spend", "predicate": "approval_authority", "value": "Engineering Manager"},
    )
    assert res_auth is not None and res_auth[0] == ContradictionType.authority

    # 4. Process
    res_proc = _evaluate_deterministic_pair(
        {"subject": "SOC2 Access", "predicate": "mfa_requirement", "value": "required"},
        {"subject": "SOC2 Access", "predicate": "mfa_requirement", "value": "optional"},
    )
    assert res_proc is not None and res_proc[0] == ContradictionType.process


def test_false_positive_controls_scope_dates_and_equivalent_units():
    # Different scopes -> NOT a contradiction
    assert (
        _evaluate_deterministic_pair(
            {"subject": "Refund", "predicate": "refund_window", "value": "7", "unit": "days", "condition_scope": "consumer"},
            {"subject": "Refund", "predicate": "refund_window", "value": "30", "unit": "days", "condition_scope": "enterprise"},
        )
        is None
    )

    # Different effective dates on policy evolution -> NOT a contradiction
    assert (
        _evaluate_deterministic_pair(
            {"subject": "Refund", "predicate": "refund_window", "value": "7", "unit": "days", "effective_date": date(2024, 1, 1)},
            {"subject": "Refund", "predicate": "refund_window", "value": "14", "unit": "days", "effective_date": date(2025, 1, 1)},
        )
        is None
    )

    # Equivalent units (14 days == 2 weeks) -> NOT a contradiction
    assert (
        _evaluate_deterministic_pair(
            {"subject": "Refund", "predicate": "refund_window", "value": "14", "unit": "days"},
            {"subject": "Refund", "predicate": "refund_window", "value": "2", "unit": "weeks"},
        )
        is None
    )


def test_contradictions_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/contradictions").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/contradictions/scan").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/contradictions/{uuid4()}/review").status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase4_contradictions_scan_review_lifecycle_and_rls_rollback():
    tag = uuid4().hex[:8]
    editor_a = AuthenticatedUser(id=uuid4(), email=f"court-editor-{tag}@example.com", full_name="Court Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"court-viewer-{tag}@example.com", full_name="Court Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"court-other-{tag}@example.com", full_name="Court Other")

    txt_content = (
        b"Policy A: Standard refund window is 7 days.\n"
        b"Policy B: Standard refund window is 14 days.\n"
        b"Policy C: Enterprise refund window is 30 days.\n"
    )

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            for u in (editor_a, viewer_a, other_b):
                db.execute(
                    text(
                        "INSERT INTO auth.users (id, email, raw_user_meta_data) "
                        "VALUES (:id, :email, CAST(:meta AS jsonb))"
                    ),
                    {"id": str(u.id), "email": u.email, "meta": f'{{"full_name": "{u.full_name}"}}'},
                )

            def switch_user(u: AuthenticatedUser):
                db.execute(text("SET LOCAL ROLE authenticated"))
                db.execute(text("SELECT set_config('request.jwt.claim.sub', :s, true)"), {"s": str(u.id)})
                db.execute(text("SELECT set_config('request.jwt.claim.email', :e, true)"), {"e": u.email})
                db.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": serialize_jwt_claims(u)})

            switch_user(editor_a)
            org_a = org_service.create_organization(
                db, editor_a, OrgCreateRequest(name="Court Org A", slug=f"court-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(db, editor_a, org_a.id, "policies.txt", txt_content)
            dv_id = up.version.id
            text_str = txt_content.decode("utf-8").strip()

            def _span(substr: str):
                s = text_str.index(substr)
                return s, s + len(substr), substr

            s1, e1, q1 = _span("Policy A: Standard refund window is 7 days.")
            c1 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.policy, confidence=0.95,
                    subject="Refund Policy", predicate="refund_window", value="7", unit="days",
                    condition_scope="standard", document_version_id=dv_id,
                    char_start=s1, char_end=e1, excerpt=q1, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            s2, e2, q2 = _span("Policy B: Standard refund window is 14 days.")
            c2 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.policy, confidence=0.92,
                    subject="Refund Policy", predicate="refund_window", value="14", unit="days",
                    condition_scope="standard", document_version_id=dv_id,
                    char_start=s2, char_end=e2, excerpt=q2, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # Scoped enterprise claim should NOT conflict with standard claims
            s3, e3, q3 = _span("Policy C: Enterprise refund window is 30 days.")
            claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q3, claim_kind=ClaimKind.policy, confidence=0.95,
                    subject="Refund Policy", predicate="refund_window", value="30", unit="days",
                    condition_scope="enterprise", document_version_id=dv_id,
                    char_start=s3, char_end=e3, excerpt=q3, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # 1. Scan detects ONLY c1 vs c2 (numerical)
            scan1 = contradiction_service.scan_contradictions(db, editor_a, org_a.id)
            assert scan1.scanned_claims == 3
            assert scan1.newly_detected == 1
            finding = scan1.findings[0]
            assert finding.contradiction_type == ContradictionType.numerical

            # 2. Second scan creates 0 duplicates
            scan2 = contradiction_service.scan_contradictions(db, editor_a, org_a.id)
            assert scan2.newly_detected == 0

            # 3. Confirm review marks contradiction confirmed and transitions both active claims to disputed
            reviewed = contradiction_service.review_contradiction(
                db, editor_a, org_a.id, finding.id,
                ContradictionReviewRequest(decision=ReviewDecision.confirm, notes="Confirmed 7 vs 14 conflict"),
            )
            assert reviewed.status.value == "confirmed"
            assert len(reviewed.reviews) == 1
            assert reviewed.claim_a.lifecycle_status == ClaimLifecycleStatus.disputed
            assert reviewed.claim_b.lifecycle_status == ClaimLifecycleStatus.disputed

            # 4. Viewer cannot scan or review (403)
            switch_user(viewer_a)
            assert len(contradiction_service.list_contradictions(db, viewer_a, org_a.id)) == 1
            with pytest.raises(Exception) as exc_v:
                contradiction_service.scan_contradictions(db, viewer_a, org_a.id)
            assert "403" in str(exc_v.value)

            # 5. Cross-org isolation (404)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                contradiction_service.get_contradiction_detail(db, other_b, org_a.id, finding.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
