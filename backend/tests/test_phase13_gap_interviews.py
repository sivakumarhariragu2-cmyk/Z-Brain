from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError
from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.main import app
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.gap_interviews import (
    GapSeverity,
    InterviewCreateRequest,
    InterviewStatus,
    InterviewType,
    InterviewUpdateRequest,
    QuestionCreateRequest,
    QuestionStatus,
    QuestionStatusRequest,
    ResponseCreateRequest,
)
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import gap_interviews as gi_service
from app.services import orgs as org_service

client = TestClient(app)
_engine = create_engine(settings.sqlalchemy_database_url, pool_pre_ping=True)


def test_gap_interviews_endpoints_require_auth():
    oid = str(uuid4())
    iid = str(uuid4())
    qid = str(uuid4())
    assert client.get(f"/api/v1/orgs/{oid}/gap-interviews/metrics").status_code == 401
    assert client.get(f"/api/v1/orgs/{oid}/gap-interviews/gaps").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews/gaps/refresh").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews/gaps/{iid}/resolve").status_code == 401
    assert client.get(f"/api/v1/orgs/{oid}/gap-interviews").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews", json={"title": "Test"}).status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews/{iid}/questions/generate").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews/questions/{qid}/responses", json={"answer_text": "Yes"}).status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/gap-interviews/{iid}/extract-claims").status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase13_gap_interviews_lifecycle_ai_extraction_and_rls_rollback(monkeypatch):
    tag = uuid4().hex[:8]
    owner_a = AuthenticatedUser(id=uuid4(), email=f"gi-owner-{tag}@example.com", full_name="GI Owner")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"gi-view-{tag}@example.com", full_name="GI Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"gi-other-{tag}@example.com", full_name="GI Other")

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            db.execute(text("SET LOCAL statement_timeout = '60s'"))
            db.execute(text("SET LOCAL idle_in_transaction_session_timeout = '300s'"))
            for u in (owner_a, viewer_a, other_b):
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
                db, owner_a, OrgCreateRequest(name="GI Org A", slug=f"gi-org-{tag}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            # 1. Empty org handling
            m0 = gi_service.get_metrics(db, owner_a, org_a.id)
            assert m0.total_gaps == 0
            assert m0.total_interviews == 0

            # 2. Seed undocumented document + existing claim (to trigger duplicate/contradiction warning)
            up = doc_service.upload_document(
                db, owner_a, org_a.id, "incident-process.txt", b"Incident escalation runbook draft."
            )
            doc_service.upload_document(
                db, owner_a, org_a.id, "undoc-policy.txt", b"Refund policy needs clarification."
            )
            claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement="Standard refund window is 7 days.", claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund", predicate="refund_window", value="7", unit="days",
                    document_version_id=up.version.id, char_start=0, char_end=8, excerpt="Incident",
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # 3. Refresh gaps twice -> no duplicates
            g1 = gi_service.refresh_gaps(db, owner_a, org_a.id)
            g2 = gi_service.refresh_gaps(db, owner_a, org_a.id)
            assert g1.total >= 1
            assert g1.total == g2.total
            target_gap = g2.items[0]

            # 4. Create interview + lifecycle transitions (draft -> in_progress -> completed, invalid rejected)
            iv = gi_service.create_interview(
                db, owner_a, org_a.id,
                InterviewCreateRequest(
                    gap_id=target_gap.id,
                    title="Clarify Refund & Escalation Policy",
                    interview_type=InterviewType.policy_clarification,
                    priority=GapSeverity.high,
                    interviewee_id=owner_a.id,
                ),
            )
            assert iv.status == InterviewStatus.draft

            # Invalid transition draft -> completed rejected (400)
            with pytest.raises(Exception) as exc_tr:
                gi_service.update_interview(
                    db, owner_a, org_a.id, iv.id, InterviewUpdateRequest(status=InterviewStatus.completed)
                )
            assert "400" in str(exc_tr.value)

            iv = gi_service.update_interview(
                db, owner_a, org_a.id, iv.id, InterviewUpdateRequest(status=InterviewStatus.in_progress)
            )
            assert iv.status == InterviewStatus.in_progress

            # 5. Gemini failure handling (503) + Manual question + Live AI question generation
            def _fail_llm():
                raise AIProviderError("Simulated Gemini outage")

            monkeypatch.setattr(gi_service, "get_llm_provider", _fail_llm)
            with pytest.raises(Exception) as exc_ai:
                gi_service.generate_ai_questions(db, owner_a, org_a.id, iv.id)
            assert "503" in str(exc_ai.value)
            monkeypatch.undo()

            iv = gi_service.add_question(
                db, owner_a, org_a.id, iv.id, QuestionCreateRequest(prompt="What is the approved refund window?")
            )
            assert len(iv.questions) == 1

            if settings.GEMINI_API_KEY:
                iv = gi_service.generate_ai_questions(db, owner_a, org_a.id, iv.id)
                assert len(iv.questions) >= 2
                assert any(q.is_ai_generated for q in iv.questions)

            # 6. Response creation & immutable history preservation
            q0 = iv.questions[0]
            iv = gi_service.save_response(
                db, owner_a, org_a.id, q0.id,
                ResponseCreateRequest(answer_text="Initial draft: Standard refund window is 10 days.", question_status=QuestionStatus.needs_followup),
            )
            iv = gi_service.save_response(
                db, owner_a, org_a.id, q0.id,
                ResponseCreateRequest(answer_text="Confirmed: Standard refund window is 14 days for all retail orders.", question_status=QuestionStatus.answered),
            )
            assert len(iv.questions[0].responses) == 2

            # Cannot resolve gap before interview completed & claim submitted (409)
            with pytest.raises(Exception) as exc_gap:
                gi_service.resolve_gap(db, owner_a, org_a.id, target_gap.id)
            assert "409" in str(exc_gap.value)

            # 7. Complete interview, extract candidate claims, submit as proposed claim, resolve gap
            iv = gi_service.update_interview(
                db, owner_a, org_a.id, iv.id, InterviewUpdateRequest(status=InterviewStatus.completed)
            )
            assert iv.status == InterviewStatus.completed

            iv = gi_service.extract_candidate_claims(db, owner_a, org_a.id, iv.id)
            assert len(iv.candidates) >= 1
            cand = iv.candidates[0]
            assert cand.status == "pending_review"

            iv = gi_service.approve_candidate_claim(db, owner_a, org_a.id, iv.id, cand.candidate_id)
            submitted = next(c for c in iv.candidates if c.candidate_id == cand.candidate_id)
            assert submitted.status == "submitted_to_ledger"
            assert submitted.created_claim_id is not None

            # Verify created claim is 'proposed' (not auto-verified)
            ledger_claim = claim_service.get_claim_detail(db, owner_a, org_a.id, submitted.created_claim_id)
            assert ledger_claim.lifecycle_status == ClaimLifecycleStatus.proposed

            # Now gap closure succeeds
            resolved_gap = gi_service.resolve_gap(db, owner_a, org_a.id, target_gap.id)
            assert resolved_gap.status.value == "resolved"

            metrics = gi_service.get_metrics(db, owner_a, org_a.id)
            assert metrics.completed_interviews == 1
            assert metrics.claims_approved >= 1
            assert metrics.resolved_gaps == 1

            # 8. Viewer RBAC (403) & Cross-org RLS (404)
            switch_user(viewer_a)
            assert len(gi_service.list_interviews(db, viewer_a, org_a.id)) == 1
            with pytest.raises(Exception) as exc_v:
                gi_service.refresh_gaps(db, viewer_a, org_a.id)
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                gi_service.list_gaps(db, other_b, org_a.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
