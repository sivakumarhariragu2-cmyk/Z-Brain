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
from app.schemas.feedback import (
    FeedbackApproveCorrectionRequest,
    FeedbackAssignRequest,
    FeedbackCreateRequest,
    FeedbackReviewRequest,
    FeedbackStatus,
    FeedbackTargetType,
)
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import contradictions as contradiction_service
from app.services import documents as doc_service
from app.services import feedback as fb_service
from app.services import orgs as org_service

client = TestClient(app)


def test_feedback_endpoints_require_auth():
    org_id = uuid4()
    fid = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/feedback").status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/feedback/analytics").status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/feedback",
        json={"target_type": "claim", "target_id": str(uuid4()), "comment": "test"},
    ).status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/feedback/{fid}/assign",
        json={"assignee_user_id": str(uuid4())},
    ).status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/feedback/{fid}/review",
        json={"status": "accepted"},
    ).status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/feedback/{fid}/approve-correction",
        json={},
    ).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase11_feedback_workflow_corrections_analytics_and_rls_rollback():
    tag = uuid4().hex[:8]
    owner_a = AuthenticatedUser(id=uuid4(), email=f"fb-owner-{tag}@example.com", full_name="FB Owner")
    reviewer_a = AuthenticatedUser(id=uuid4(), email=f"fb-rev-{tag}@example.com", full_name="FB Reviewer")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"fb-view-{tag}@example.com", full_name="FB Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"fb-other-{tag}@example.com", full_name="FB Other")

    doc_bytes = (
        b"Refund A: Standard refund window is 7 days.\n"
        b"Refund B: Standard refund window is 14 days.\n"
    )

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            db.execute(text("SET LOCAL statement_timeout = '60s'"))
            for u in (owner_a, reviewer_a, viewer_a, other_b):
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

            switch_user(owner_a)
            org_a = org_service.create_organization(
                db, owner_a, OrgCreateRequest(name="FB Org A", slug=f"fb-org-{tag}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'reviewer')"),
                {"o": str(org_a.id), "u": str(reviewer_a.id)},
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(db, owner_a, org_a.id, "fb.txt", doc_bytes)
            txt = doc_bytes.decode().strip()

            q1 = "Refund A: Standard refund window is 7 days."
            s1 = txt.index(q1)
            c1 = claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund", predicate="refund_window", value="7", unit="days",
                    condition_scope="standard", document_version_id=up.version.id,
                    char_start=s1, char_end=s1 + len(q1), excerpt=q1,
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )
            q2 = "Refund B: Standard refund window is 14 days."
            s2 = txt.index(q2)
            claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund", predicate="refund_window", value="14", unit="days",
                    condition_scope="standard", document_version_id=up.version.id,
                    char_start=s2, char_end=s2 + len(q2), excerpt=q2,
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )
            scan = contradiction_service.scan_contradictions(db, owner_a, org_a.id)
            x1 = scan.findings[0]

            # 1. Reviewer submits correction feedback on C1
            switch_user(reviewer_a)
            fb1 = fb_service.create_feedback(
                db, reviewer_a, org_a.id,
                FeedbackCreateRequest(
                    target_type=FeedbackTargetType.claim,
                    target_id=c1.id,
                    is_helpful=False,
                    reason="Outdated value",
                    correction_text="Standard refund window is 14 days.",
                    proposed_value="14",
                    proposed_unit="days",
                ),
            )
            assert fb1.status == FeedbackStatus.corrected

            # 2. Reviewer submits false-positive feedback on contradiction X1 and tests duplicate guard
            fb2 = fb_service.create_feedback(
                db, reviewer_a, org_a.id,
                FeedbackCreateRequest(
                    target_type=FeedbackTargetType.contradiction,
                    target_id=x1.id,
                    is_false_positive=True,
                    reason="False positive in test",
                ),
            )
            assert fb2.status == FeedbackStatus.pending
            with pytest.raises(Exception) as exc_dup:
                fb_service.create_feedback(
                    db, reviewer_a, org_a.id,
                    FeedbackCreateRequest(
                        target_type=FeedbackTargetType.contradiction,
                        target_id=x1.id,
                        comment="Duplicate",
                    ),
                )
            assert "409" in str(exc_dup.value)

            # 3. Assign fb2 to owner_a, then dismiss it
            assigned = fb_service.assign_feedback(
                db, reviewer_a, org_a.id, fb2.id,
                FeedbackAssignRequest(assignee_user_id=owner_a.id),
            )
            assert assigned.status == FeedbackStatus.assigned
            assert assigned.assigned_to == owner_a.id

            dismissed = fb_service.review_feedback(
                db, reviewer_a, org_a.id, fb2.id,
                FeedbackReviewRequest(status=FeedbackStatus.dismissed, notes="Verified FP"),
            )
            assert dismissed.status == FeedbackStatus.dismissed

            # 4. Reviewer cannot approve correction (403)
            with pytest.raises(Exception) as exc_rev:
                fb_service.approve_correction(
                    db, reviewer_a, org_a.id, fb1.id, FeedbackApproveCorrectionRequest()
                )
            assert "403" in str(exc_rev.value)

            # 5. Owner approves correction -> creates C1 v2 (14 days) without overwriting v1
            switch_user(owner_a)
            approved = fb_service.approve_correction(
                db, owner_a, org_a.id, fb1.id, FeedbackApproveCorrectionRequest(notes="Approved")
            )
            assert approved.status == FeedbackStatus.approved
            assert len(approved.history) >= 2
            c1_after = claim_service.get_claim_detail(db, owner_a, org_a.id, c1.id)
            assert c1_after.version_count == 2
            assert c1_after.value == "14"

            # 5b. Invalid transitions on terminal statuses are rejected (400)
            with pytest.raises(Exception) as exc_dup_app:
                fb_service.approve_correction(
                    db, owner_a, org_a.id, fb1.id, FeedbackApproveCorrectionRequest(notes="Again")
                )
            assert "400" in str(exc_dup_app.value)

            with pytest.raises(Exception) as exc_term_rev:
                fb_service.review_feedback(
                    db, owner_a, org_a.id, fb1.id, FeedbackReviewRequest(status=FeedbackStatus.dismissed)
                )
            assert "400" in str(exc_term_rev.value)

            with pytest.raises(Exception) as exc_term_assign:
                fb_service.assign_feedback(
                    db, owner_a, org_a.id, fb2.id, FeedbackAssignRequest(assignee_user_id=reviewer_a.id)
                )
            assert "400" in str(exc_term_assign.value)

            # 6. Analytics reflect real counts & recommendations
            stats = fb_service.get_feedback_analytics(db, owner_a, org_a.id)
            assert stats.total_feedback == 2
            assert stats.approved_count == 1
            assert stats.dismissed_count == 1
            assert stats.false_positive_count == 1
            assert len(stats.recommendations) >= 1

            # 7. Viewer RBAC & Cross-org RLS isolation
            switch_user(viewer_a)
            assert len(fb_service.list_feedback(db, viewer_a, org_a.id)) == 2
            with pytest.raises(Exception) as exc_v:
                fb_service.create_feedback(
                    db, viewer_a, org_a.id,
                    FeedbackCreateRequest(target_type=FeedbackTargetType.claim, target_id=c1.id, comment="No"),
                )
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                fb_service.list_feedback(db, other_b, org_a.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
