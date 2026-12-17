from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.blast_radius import (
    DependencyCreateRequest,
    DependencyType,
    ImpactLevel,
)
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.orgs import OrgCreateRequest
from app.services import blast_radius as br_service
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import orgs as org_service

client = TestClient(app)


def test_blast_radius_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/blast-radius/dependencies").status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/blast-radius/claims/{uuid4()}").status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/blast-radius/dependencies",
        json={"from_claim_id": str(uuid4()), "to_claim_id": str(uuid4())},
    ).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase6_blast_radius_discovery_direct_indirect_potential_and_rls_rollback():
    editor_a = AuthenticatedUser(id=uuid4(), email="br-editor@example.com", full_name="BR Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="br-viewer@example.com", full_name="BR Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="br-other@example.com", full_name="BR Other")

    doc1_bytes = (
        b"Claim 1: Standard refund window is 14 days.\n"
        b"Claim 4: Refund escalation requires manager sign-off.\n"
    )
    doc2_bytes = (
        b"Claim 2: Billing system must support 14-day reversals.\n"
        b"Claim 3: Finance reconciliation runs after reversal window.\n"
        b"Claim 5: Office badges expire after 12 months.\n"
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
                db, editor_a, OrgCreateRequest(name="BR Org A", slug=f"br-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up1 = doc_service.upload_document(db, editor_a, org_a.id, "refund-sop.txt", doc1_bytes)
            up2 = doc_service.upload_document(db, editor_a, org_a.id, "billing-sop.txt", doc2_bytes)
            t1 = doc1_bytes.decode().strip()
            t2 = doc2_bytes.decode().strip()

            def _mk_claim(txt: str, dv_id, substr: str, subj: str, pred: str):
                s = txt.index(substr)
                return claim_service.create_claim(
                    db, editor_a, org_a.id,
                    ClaimCreateRequest(
                        statement=substr, claim_kind=ClaimKind.policy, confidence=0.9,
                        subject=subj, predicate=pred, document_version_id=dv_id,
                        char_start=s, char_end=s + len(substr), excerpt=substr,
                        lifecycle_status=ClaimLifecycleStatus.active,
                    ),
                )

            c1 = _mk_claim(t1, up1.version.id, "Claim 1: Standard refund window is 14 days.", "Refund", "window")
            c2 = _mk_claim(t2, up2.version.id, "Claim 2: Billing system must support 14-day reversals.", "Billing", "reversal_support")
            c3 = _mk_claim(t2, up2.version.id, "Claim 3: Finance reconciliation runs after reversal window.", "Finance", "reconciliation")
            c4 = _mk_claim(t1, up1.version.id, "Claim 4: Refund escalation requires manager sign-off.", "Refund", "escalation")
            c5 = _mk_claim(t2, up2.version.id, "Claim 5: Office badges expire after 12 months.", "Security", "badge_expiry")

            # Link C1 -> C2 (direct) and C2 -> C3 (indirect from C1)
            br_service.create_dependency(
                db, editor_a, org_a.id,
                DependencyCreateRequest(
                    from_claim_id=c1.id, to_claim_id=c2.id,
                    dependency_type=DependencyType.impacts, notes="Reversal window drives billing SLA",
                ),
            )
            br_service.create_dependency(
                db, editor_a, org_a.id,
                DependencyCreateRequest(
                    from_claim_id=c2.id, to_claim_id=c3.id,
                    dependency_type=DependencyType.depends_on, notes="Reconciliation waits on reversals",
                ),
            )

            analysis = br_service.analyze_blast_radius(db, editor_a, org_a.id, c1.id, max_depth=6)
            by_id = {item.claim_id: item for item in analysis.impacted_claims}

            assert c2.id in by_id
            assert by_id[c2.id].impact_level == ImpactLevel.direct
            assert by_id[c2.id].confirmed is True
            assert by_id[c2.id].depth == 1

            assert c3.id in by_id
            assert by_id[c3.id].impact_level == ImpactLevel.indirect
            assert by_id[c3.id].confirmed is True
            assert by_id[c3.id].depth == 2

            assert c4.id in by_id
            assert by_id[c4.id].impact_level == ImpactLevel.potential
            assert by_id[c4.id].confirmed is False
            assert "refund-sop.txt" in by_id[c4.id].explanation

            # Unrelated C5 must NEVER be fabricated into blast radius
            assert c5.id not in by_id

            doc_titles = {d.title for d in analysis.impacted_documents}
            assert "refund-sop.txt" in doc_titles
            assert "billing-sop.txt" in doc_titles

            # Viewer can read but cannot create dependency (403)
            switch_user(viewer_a)
            v_res = br_service.analyze_blast_radius(db, viewer_a, org_a.id, c1.id)
            assert len(v_res.impacted_claims) >= 2
            with pytest.raises(Exception) as exc_v:
                br_service.create_dependency(
                    db, viewer_a, org_a.id,
                    DependencyCreateRequest(from_claim_id=c1.id, to_claim_id=c5.id),
                )
            assert "403" in str(exc_v.value)

            # Cross-org RLS isolation (404)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                br_service.analyze_blast_radius(db, other_b, org_a.id, c1.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
