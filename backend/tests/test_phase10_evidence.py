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
from app.schemas.evidence import IntegrityStatus, ReverifyRequest
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import evidence as ev_service
from app.services import orgs as org_service
from app.services.evidence import _evaluate_span

client = TestClient(app)


def test_evidence_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/evidence/integrity").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/evidence/verify").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/evidence/{uuid4()}/reverify", json={}).status_code == 401


def test_evaluate_span_detects_out_of_bounds_and_checksum_mismatch():
    st, ok, _ = _evaluate_span(
        {
            "doc_status": "ready",
            "extracted_text": "Short text",
            "char_start": 0,
            "char_end": 999,
            "excerpt": "Short text",
            "excerpt_sha256": "a" * 64,
            "locator": "page:1",
            "chunk_page": 1,
            "document_version_id": "v1",
            "current_version_id": "v1",
            "dv_sha256": "b" * 64,
            "doc_sha256": "b" * 64,
            "version_number": 1,
        }
    )
    assert st == IntegrityStatus.failed
    assert ok is False


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase10_evidence_integrity_checks_reverify_audit_and_rls_rollback():
    tag = uuid4().hex[:8]
    editor_a = AuthenticatedUser(id=uuid4(), email=f"ev-editor-{tag}@example.com", full_name="EV Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"ev-viewer-{tag}@example.com", full_name="EV Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"ev-other-{tag}@example.com", full_name="EV Other")

    v1_bytes = b"Policy: Standard refund window is 14 days."
    v2_bytes = b"Preamble added.\nPolicy: Standard refund window is 14 days."

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            db.execute(text("SET LOCAL statement_timeout = '60s'"))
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
                db, editor_a, OrgCreateRequest(name="EV Org A", slug=f"ev-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up1 = doc_service.upload_document(db, editor_a, org_a.id, "ev.txt", v1_bytes)
            excerpt = "Policy: Standard refund window is 14 days."
            claim = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=excerpt, claim_kind=ClaimKind.policy, confidence=0.95,
                    document_version_id=up1.version.id, char_start=0, char_end=len(excerpt),
                    excerpt=excerpt, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # 1. Verified initially
            rep1 = ev_service.get_integrity_report(db, editor_a, org_a.id)
            assert rep1.verified_count == 1
            span_id = rep1.items[0].span_id

            # 2. Upload v2 -> needs_reverification, then realign to v2 -> verified
            doc_service.upload_document(db, editor_a, org_a.id, "ev-v2.txt", v2_bytes, document_id=up1.document.id)
            rep2 = ev_service.get_integrity_report(db, editor_a, org_a.id)
            assert rep2.needs_reverification_count == 1

            realigned = ev_service.reverify_span(db, editor_a, org_a.id, span_id, ReverifyRequest(realign_to_current=True))
            assert realigned.status == IntegrityStatus.verified
            assert realigned.is_current_document_version is True

            # 3. Simulate post-upload document modification -> verify_and_record flags FAILED + logs audit
            db.execute(
                text("UPDATE public.document_versions SET extracted_text = 'TAMPERED TEXT' WHERE id = :dv"),
                {"dv": str(realigned.document_version_id)},
            )
            rep3 = ev_service.verify_and_record_integrity(db, editor_a, org_a.id)
            assert rep3.failed_count == 1
            assert rep3.items[0].stored_integrity_ok is False
            assert len(rep3.history) >= 2

            # 4. Simulate archived/missing document -> MISSING
            db.execute(
                text("UPDATE public.documents SET status = 'archived' WHERE id = :did"),
                {"did": str(up1.document.id)},
            )
            rep4 = ev_service.get_integrity_report(db, editor_a, org_a.id)
            assert rep4.missing_count == 1

            # 5. Viewer RBAC (403 on verify/reverify) & Cross-org RLS isolation (404)
            switch_user(viewer_a)
            assert ev_service.get_integrity_report(db, viewer_a, org_a.id).total_spans == 1
            with pytest.raises(Exception) as exc_v:
                ev_service.verify_and_record_integrity(db, viewer_a, org_a.id)
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                ev_service.get_integrity_report(db, other_b, org_a.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
