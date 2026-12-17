from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.answers import AskQuestionRequest
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.orgs import OrgCreateRequest
from app.services import answers as answer_service
from app.services import claims as claim_service
from app.services import contradictions as contradiction_service
from app.services import documents as doc_service
from app.services import orgs as org_service

client = TestClient(app)


def test_answers_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/answers").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/answers/ask", json={"question": "test"}).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase5_answers_grounded_disputes_insufficient_and_rls_rollback():
    tag = uuid4().hex[:8]
    editor_a = AuthenticatedUser(id=uuid4(), email=f"ans-editor-{tag}@example.com", full_name="Ans Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"ans-viewer-{tag}@example.com", full_name="Ans Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"ans-other-{tag}@example.com", full_name="Ans Other")

    txt_content = (
        b"Security: VPN access requires hardware token MFA.\n"
        b"Refund A: Standard refund window is 7 days.\n"
        b"Refund B: Standard refund window is 14 days.\n"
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
                db, editor_a, OrgCreateRequest(name="Ans Org A", slug=f"ans-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(db, editor_a, org_a.id, "handbook.txt", txt_content)
            dv_id = up.version.id
            text_str = txt_content.decode("utf-8").strip()

            def _span(substr: str):
                s = text_str.index(substr)
                return s, s + len(substr), substr

            s1, e1, q1 = _span("Security: VPN access requires hardware token MFA.")
            claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.policy, confidence=0.95,
                    subject="VPN access", predicate="mfa_requirement", value="hardware_token",
                    document_version_id=dv_id, char_start=s1, char_end=e1, excerpt=q1,
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            s2, e2, q2 = _span("Refund A: Standard refund window is 7 days.")
            claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund Policy", predicate="refund_window", value="7", unit="days",
                    condition_scope="standard", document_version_id=dv_id,
                    char_start=s2, char_end=e2, excerpt=q2, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            s3, e3, q3 = _span("Refund B: Standard refund window is 14 days.")
            claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q3, claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund Policy", predicate="refund_window", value="14", unit="days",
                    condition_scope="standard", document_version_id=dv_id,
                    char_start=s3, char_end=e3, excerpt=q3, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            contradiction_service.scan_contradictions(db, editor_a, org_a.id)

            # 1. Grounded verified answer
            ans_vpn = answer_service.ask_question(
                db, editor_a, org_a.id, AskQuestionRequest(question="What does VPN access require?")
            )
            assert ans_vpn.insufficient_evidence is False
            assert ans_vpn.has_disputes is False
            assert ans_vpn.evidence_summary == "verified"
            assert len(ans_vpn.citations) == 1
            assert ans_vpn.citations[0].integrity_ok is True
            assert "hardware token MFA" in ans_vpn.answer_text

            # 2. Dispute-aware answer (presents both sides, flags trigger has_disputes=True)
            ans_ref = answer_service.ask_question(
                db, editor_a, org_a.id, AskQuestionRequest(question="What is our standard refund window?")
            )
            assert ans_ref.insufficient_evidence is False
            assert ans_ref.has_disputes is True
            assert ans_ref.evidence_summary == "disputed"
            assert len(ans_ref.contradictions) == 1
            assert len(ans_ref.citations) == 2
            assert all(c.is_disputed for c in ans_ref.citations)
            assert "7 days" in ans_ref.answer_text and "14 days" in ans_ref.answer_text

            # 3. Insufficient evidence
            ans_none = answer_service.ask_question(
                db, editor_a, org_a.id, AskQuestionRequest(question="What is our quantum computing budget?")
            )
            assert ans_none.insufficient_evidence is True
            assert ans_none.confidence == 0.0
            assert ans_none.citations == []

            # 4. Viewer RBAC & Cross-org RLS isolation
            switch_user(viewer_a)
            assert len(answer_service.list_query_history(db, viewer_a, org_a.id)) == 3
            with pytest.raises(Exception) as exc_v:
                answer_service.ask_question(db, viewer_a, org_a.id, AskQuestionRequest(question="VPN?"))
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                answer_service.list_query_history(db, other_b, org_a.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
