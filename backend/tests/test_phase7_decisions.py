from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.claims import (
    ClaimCreateRequest,
    ClaimKind,
    ClaimLifecycleStatus,
    ClaimTransitionRequest,
)
from app.schemas.lineage import (
    DecisionCreateRequest,
    DecisionEntityType,
    DecisionLinkCreateRequest,
    DecisionRelation,
    DecisionStatus,
    DecisionType,
)
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import lineage as lineage_service
from app.services import orgs as org_service

client = TestClient(app)


def test_decisions_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/decisions").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/decisions", json={"title": "Test"}).status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/decisions/{uuid4()}/lineage").status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase7_decision_lineage_and_rls_rollback():
    editor_a = AuthenticatedUser(id=uuid4(), email="dec-editor@example.com", full_name="Dec Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="dec-viewer@example.com", full_name="Dec Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="dec-other@example.com", full_name="Dec Other")

    doc_a_bytes = (
        b"Support: Customer retention rose 18% with 14-day refunds.\n"
        b"Oppose: Support ticket volume increases by 5%.\n"
    )
    doc_b_bytes = b"Other org confidential policy.\n"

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

            # Setup Org B first to get a cross-org claim C3
            switch_user(other_b)
            org_b = org_service.create_organization(
                db, other_b, OrgCreateRequest(name="Dec Org B", slug=f"dec-orgb-{uuid4().hex[:8]}")
            )
            up_b = doc_service.upload_document(db, other_b, org_b.id, "orgb.txt", doc_b_bytes)
            c3 = claim_service.create_claim(
                db, other_b, org_b.id,
                ClaimCreateRequest(
                    statement="Other org confidential policy.", claim_kind=ClaimKind.policy,
                    confidence=0.9, document_version_id=up_b.version.id,
                    char_start=0, char_end=30, excerpt="Other org confidential policy.",
                ),
            )

            # Setup Org A
            switch_user(editor_a)
            org_a = org_service.create_organization(
                db, editor_a, OrgCreateRequest(name="Dec Org A", slug=f"dec-orga-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up_a = doc_service.upload_document(db, editor_a, org_a.id, "metrics.txt", doc_a_bytes)
            txt_a = doc_a_bytes.decode().strip()

            s1 = txt_a.index("Support: Customer retention rose 18% with 14-day refunds.")
            q1 = "Support: Customer retention rose 18% with 14-day refunds."
            c1 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.metric, confidence=0.92,
                    document_version_id=up_a.version.id, char_start=s1, char_end=s1 + len(q1),
                    excerpt=q1, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            s2 = txt_a.index("Oppose: Support ticket volume increases by 5%.")
            q2 = "Oppose: Support ticket volume increases by 5%."
            c2 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.fact, confidence=0.85,
                    document_version_id=up_a.version.id, char_start=s2, char_end=s2 + len(q2),
                    excerpt=q2, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # 1. Create decision
            dec = lineage_service.create_decision(
                db, editor_a, org_a.id,
                DecisionCreateRequest(
                    title="Extend refund window to 14 days",
                    rationale="Retention gains outweigh 5% ticket increase.",
                    decision_type=DecisionType.policy,
                    status=DecisionStatus.approved,
                ),
            )
            assert dec.status == DecisionStatus.approved

            # 2. Link supporting claim, opposing claim, and document
            lineage_service.add_decision_link(
                db, editor_a, org_a.id, dec.id,
                DecisionLinkCreateRequest(entity_type=DecisionEntityType.claim, entity_id=c1.id, relation=DecisionRelation.based_on),
            )
            lineage_service.add_decision_link(
                db, editor_a, org_a.id, dec.id,
                DecisionLinkCreateRequest(entity_type=DecisionEntityType.claim, entity_id=c2.id, relation=DecisionRelation.conflicts_with),
            )
            lineage_service.add_decision_link(
                db, editor_a, org_a.id, dec.id,
                DecisionLinkCreateRequest(entity_type=DecisionEntityType.document, entity_id=up_a.document.id, relation=DecisionRelation.based_on),
            )

            # 3. Cross-org linked entity rejected (404)
            with pytest.raises(Exception) as exc_cross:
                lineage_service.add_decision_link(
                    db, editor_a, org_a.id, dec.id,
                    DecisionLinkCreateRequest(entity_type=DecisionEntityType.claim, entity_id=c3.id, relation=DecisionRelation.based_on),
                )
            assert "404" in str(exc_cross.value)

            # 4. Lineage shows supporting vs opposing + timeline
            lin = lineage_service.get_decision_lineage(db, editor_a, org_a.id, dec.id)
            assert len(lin.supporting_claims) == 1
            assert lin.supporting_claims[0].claim_id == c1.id
            assert len(lin.opposing_claims) == 1
            assert lin.opposing_claims[0].claim_id == c2.id
            assert len(lin.documents) == 1
            assert lin.has_outdated_or_disputed_evidence is False
            assert len(lin.timeline) >= 2

            # 5. Disputing c1 triggers outdated/disputed evidence alert
            claim_service.transition_claim_lifecycle(
                db, editor_a, org_a.id, c1.id,
                ClaimTransitionRequest(to_status=ClaimLifecycleStatus.disputed, reason="Metrics challenged"),
            )
            lin2 = lineage_service.get_decision_lineage(db, editor_a, org_a.id, dec.id)
            assert lin2.has_outdated_or_disputed_evidence is True
            assert lin2.supporting_claims[0].is_disputed is True

            # 6. Viewer can read but cannot create decision (403)
            switch_user(viewer_a)
            assert len(lineage_service.list_decisions(db, viewer_a, org_a.id)) == 1
            with pytest.raises(Exception) as exc_v:
                lineage_service.create_decision(
                    db, viewer_a, org_a.id, DecisionCreateRequest(title="Unauthorized")
                )
            assert "403" in str(exc_v.value)

            # 7. Cross-org RLS isolation (404)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                lineage_service.get_decision_lineage(db, other_b, org_a.id, dec.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
