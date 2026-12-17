from datetime import date
from uuid import uuid4

import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import LLMProvider
from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.claims import (
    ClaimKind,
    ClaimLifecycleStatus,
    ClaimTransitionRequest,
    ClaimVersionCreateRequest,
)
from app.schemas.documents import DocumentSourceType
from app.schemas.orgs import OrgCreateRequest
from app.services import claim_extraction
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import orgs as org_service
from app.services.normalization import (
    is_near_duplicate_claim,
    normalize_date,
    normalize_predicate,
    normalize_value_and_unit,
)

client = TestClient(app)


def test_normalization_dates_numbers_units_and_scope_guard():
    assert normalize_date("2025-06-01") == date(2025, 6, 1)
    assert normalize_date("1 June 2025") == date(2025, 6, 1)
    assert normalize_date("not-a-date") is None

    assert normalize_value_and_unit("$50,000", None) == ("50000", "USD")
    assert normalize_value_and_unit("14", "days") == ("14", "days")
    assert normalize_value_and_unit("15%", None) == ("15", "percent")
    assert normalize_predicate("Refund Window") == "refund_window"

    # Same statement, same scope & date -> near duplicate
    assert is_near_duplicate_claim(
        "Enterprise customers receive a 14 day refund window.",
        "enterprise",
        date(2025, 6, 1),
        "Enterprise customers",
        "refund_window",
        "14",
        "Enterprise customers receive a 14 day refund window.",
        "enterprise",
        date(2025, 6, 1),
        "Enterprise customers",
        "refund_window",
        "14",
    )

    # Different scope -> NEVER merge
    assert not is_near_duplicate_claim(
        "Customers receive a 14 day refund window.",
        "enterprise",
        date(2025, 6, 1),
        "Customers",
        "refund_window",
        "14",
        "Customers receive a 14 day refund window.",
        "consumer",
        date(2025, 6, 1),
        "Customers",
        "refund_window",
        "14",
    )

    # Different effective date -> NEVER merge
    assert not is_near_duplicate_claim(
        "Customers receive a 14 day refund window.",
        "enterprise",
        date(2025, 6, 1),
        "Customers",
        "refund_window",
        "14",
        "Customers receive a 14 day refund window.",
        "enterprise",
        date(2026, 1, 1),
        "Customers",
        "refund_window",
        "14",
    )


def test_claims_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/claims").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/claims/extract/{uuid4()}").status_code == 401


class _DeterministicTestLLM(LLMProvider):
    def generate_json(self, system_prompt: str, user_prompt: str) -> dict:
        return {
            "claims": [
                {
                    "statement": "Enterprise customers receive a 14 day refund window.",
                    "claim_kind": "policy",
                    "subject": "Enterprise customers",
                    "predicate": "Refund Window",
                    "value": "14",
                    "unit": "day",
                    "condition_scope": "enterprise",
                    "effective_date": "2025-06-01",
                    "confidence": 0.94,
                    "evidence_quote": "Enterprise customers receive a 14 day refund window.",
                }
            ]
        }


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase3_claims_extraction_versioning_lifecycle_and_rls_rollback(monkeypatch):
    monkeypatch.setattr(claim_extraction, "get_llm_provider", lambda: _DeterministicTestLLM())
    monkeypatch.setattr(claim_extraction, "get_embedding_provider", lambda: None)

    editor_a = AuthenticatedUser(id=uuid4(), email="claim-editor@example.com", full_name="Claim Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="claim-viewer@example.com", full_name="Claim Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="claim-other@example.com", full_name="Other Org User")

    pdf = fitz.open()
    p = pdf.new_page()
    p.insert_text((72, 72), "Refund Policy: Enterprise customers receive a 14 day refund window.")
    pdf_bytes = pdf.tobytes()
    pdf.close()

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
                db, editor_a, OrgCreateRequest(name="Claim Org A", slug=f"claim-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(
                db, editor_a, org_a.id, "refund-policy.pdf", pdf_bytes, source_type=DocumentSourceType.policy
            )

            # 1. Extract claims
            ext1 = claim_extraction.extract_claims_for_document(db, editor_a, org_a.id, up.document.id)
            assert ext1.extracted_count == 1
            assert ext1.skipped_duplicates == 0
            c = ext1.claims[0]
            assert c.claim_key == "CLM-001"
            assert c.predicate == "refund_window"
            assert c.value == "14"
            assert c.unit == "days"

            # 2. Verify exact evidence integrity_ok = True
            detail = claim_service.get_claim_detail(db, editor_a, org_a.id, c.id)
            assert len(detail.evidence_spans) == 1
            assert detail.evidence_spans[0].integrity_ok is True
            assert detail.evidence_spans[0].excerpt == "Enterprise customers receive a 14 day refund window."

            # 3. Re-extraction skips near-duplicate
            ext2 = claim_extraction.extract_claims_for_document(db, editor_a, org_a.id, up.document.id)
            assert ext2.extracted_count == 0
            assert ext2.skipped_duplicates == 1

            # 4. Illegal transition rejected (proposed -> superseded is not in claim_lifecycle_transitions)
            with pytest.raises(Exception) as exc_bad:
                claim_service.transition_claim_lifecycle(
                    db, editor_a, org_a.id, c.id,
                    ClaimTransitionRequest(to_status=ClaimLifecycleStatus.superseded),
                )
            assert "400" in str(exc_bad.value)

            # 5. Legal transitions: proposed -> under_review -> verified -> active
            for next_s in (
                ClaimLifecycleStatus.under_review,
                ClaimLifecycleStatus.verified,
                ClaimLifecycleStatus.active,
            ):
                detail = claim_service.transition_claim_lifecycle(
                    db, editor_a, org_a.id, c.id,
                    ClaimTransitionRequest(to_status=next_s, reason="Reviewed"),
                )
            assert detail.lifecycle_status == ClaimLifecycleStatus.active
            assert len(detail.lifecycle_events) == 3

            # 6. Versioning preserves v1 with valid_until set
            detail_v2 = claim_service.create_claim_version(
                db, editor_a, org_a.id, c.id,
                ClaimVersionCreateRequest(
                    statement="Enterprise customers receive a 30 day refund window.",
                    claim_kind=ClaimKind.policy,
                    confidence=0.96,
                    subject="Enterprise customers",
                    predicate="refund_window",
                    value="30",
                    unit="days",
                    condition_scope="enterprise",
                ),
            )
            assert len(detail_v2.versions) == 2
            v1 = next(v for v in detail_v2.versions if v.version_number == 1)
            v2 = next(v for v in detail_v2.versions if v.version_number == 2)
            assert v1.valid_until is not None
            assert v2.valid_until is None

            # 7. Viewer RBAC (403 on transition) & Cross-org RLS isolation (404)
            switch_user(viewer_a)
            assert len(claim_service.list_claims(db, viewer_a, org_a.id)) == 1
            with pytest.raises(Exception) as exc_v:
                claim_service.transition_claim_lifecycle(
                    db, viewer_a, org_a.id, c.id,
                    ClaimTransitionRequest(to_status=ClaimLifecycleStatus.disputed),
                )
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                claim_service.get_claim_detail(db, other_b, org_a.id, c.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
