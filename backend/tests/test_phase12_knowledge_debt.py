from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.main import app
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.knowledge_debt import (
    DebtAssignRequest,
    DebtCategory,
    DebtRecalculateRequest,
    DebtRemediationRequest,
    DebtStatus,
)
from app.schemas.orgs import OrgCreateRequest
from app.services import claims as claim_service
from app.services import contradictions as contradiction_service
from app.services import documents as doc_service
from app.services import knowledge_debt as debt_service
from app.services import orgs as org_service

client = TestClient(app)
_engine = create_engine(settings.sqlalchemy_database_url, pool_pre_ping=True)


def test_knowledge_debt_endpoints_require_auth():
    oid = str(uuid4())
    did = str(uuid4())
    assert client.get(f"/api/v1/orgs/{oid}/knowledge-debt/summary").status_code == 401
    assert client.get(f"/api/v1/orgs/{oid}/knowledge-debt/trends").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/knowledge-debt/recalculate", json={}).status_code == 401
    assert client.get(f"/api/v1/orgs/{oid}/knowledge-debt/items").status_code == 401
    assert client.get(f"/api/v1/orgs/{oid}/knowledge-debt/items/{did}").status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/knowledge-debt/items/{did}/assign", json={"assignee_user_id": oid}).status_code == 401
    assert client.post(f"/api/v1/orgs/{oid}/knowledge-debt/items/{did}/remediate", json={"status": "resolved"}).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase12_knowledge_debt_detection_scoring_remediation_and_rls_rollback():
    tag = uuid4().hex[:8]
    owner_a = AuthenticatedUser(id=uuid4(), email=f"kd-owner-{tag}@example.com", full_name="KD Owner")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"kd-view-{tag}@example.com", full_name="KD Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"kd-other-{tag}@example.com", full_name="KD Other")

    doc_bytes = (
        b"Policy A: Standard refund window is 7 days.\n"
        b"Policy B: Standard refund window is 14 days.\n"
    )

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            db.execute(text("SET LOCAL statement_timeout = '60s'"))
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
                db, owner_a, OrgCreateRequest(name="KD Org A", slug=f"kd-org-{tag}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            # 1. Empty organization handling
            empty_sum = debt_service.get_debt_summary(db, owner_a, org_a.id)
            assert empty_sum.has_knowledge_records is False
            assert empty_sum.overall_score == 0.0
            assert empty_sum.health_band == "No Data"

            # 2. Seed all 6 debt categories:
            # - Upload doc 1 (has claims) + doc 2 (completed with 0 claims -> documentation_gap)
            up1 = doc_service.upload_document(db, owner_a, org_a.id, "kd1.txt", doc_bytes)
            doc_service.upload_document(db, owner_a, org_a.id, "kd_empty.txt", b"Informational note without claims.")
            txt = doc_bytes.decode().strip()

            # Claim 1: Active, conflicting with Claim 2, low confidence (<0.65), no owner -> low_confidence + ownership_review + contradictory
            q1 = "Policy A: Standard refund window is 7 days."
            s1 = txt.index(q1)
            claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.policy, confidence=0.50,
                    subject="Refund", predicate="refund_window", value="7", unit="days",
                    condition_scope="standard", document_version_id=up1.version.id,
                    char_start=s1, char_end=s1 + len(q1), excerpt=q1,
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )
            # Claim 2: Active (contradicts Claim 1 -> contradictory_knowledge)
            q2 = "Policy B: Standard refund window is 14 days."
            s2 = txt.index(q2)
            claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="Refund", predicate="refund_window", value="14", unit="days",
                    condition_scope="standard", document_version_id=up1.version.id,
                    char_start=s2, char_end=s2 + len(q2), excerpt=q2,
                    lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )
            # Claim 3: Proposed, evidence deleted -> unverified_knowledge + ownership_review
            c3 = claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement="Draft SLA is 24 hours.", claim_kind=ClaimKind.policy, confidence=0.80,
                    subject="SLA", predicate="response_time", value="24", unit="hours",
                    document_version_id=up1.version.id,
                    char_start=0, char_end=6, excerpt="Policy",
                    lifecycle_status=ClaimLifecycleStatus.proposed,
                ),
            )
            db.execute(
                text("DELETE FROM public.evidence_spans WHERE claim_version_id = :cvid"),
                {"cvid": str(c3.current_version.id)},
            )
            # Claim 4: Expired -> stale_knowledge
            claim_service.create_claim(
                db, owner_a, org_a.id,
                ClaimCreateRequest(
                    statement="Legacy 2023 SLA was 48 hours.", claim_kind=ClaimKind.policy, confidence=0.90,
                    subject="SLA", predicate="legacy_response", value="48", unit="hours",
                    document_version_id=up1.version.id,
                    char_start=0, char_end=6, excerpt="Policy",
                    lifecycle_status=ClaimLifecycleStatus.expired,
                ),
            )
            contradiction_service.scan_contradictions(db, owner_a, org_a.id)

            # Knowledge gap -> documentation_gap
            gap_id = uuid4()
            db.execute(
                text("INSERT INTO public.knowledge_gaps (id, org_id, title, description) VALUES (:id, :o, 'Missing Security Policy', 'Need SOC2 controls')"),
                {"id": str(gap_id), "o": str(org_a.id)},
            )

            # 3. Recalculate twice -> deterministic, no duplicate counting, 2 snapshots for historical trend
            sum1 = debt_service.recalculate_debt(db, owner_a, org_a.id, DebtRecalculateRequest(capture_snapshot=True, notes="Run 1"))
            sum2 = debt_service.recalculate_debt(db, owner_a, org_a.id, DebtRecalculateRequest(capture_snapshot=True, notes="Run 2"))
            assert sum1.has_knowledge_records is True
            assert sum1.overall_score > 0
            assert sum1.total_open_items == sum2.total_open_items
            assert sum1.raw_weighted_points == sum2.raw_weighted_points
            assert sum2.has_historical_comparison is True

            cats = {c.category: c for c in sum2.categories}
            assert cats[DebtCategory.stale_knowledge].open_count >= 1
            assert cats[DebtCategory.unverified_knowledge].open_count >= 1
            assert cats[DebtCategory.contradictory_knowledge].open_count >= 1
            assert cats[DebtCategory.low_confidence].open_count >= 1
            assert cats[DebtCategory.ownership_review].open_count >= 1
            assert cats[DebtCategory.documentation_gap].open_count >= 1

            # 4. Filtering & pagination
            all_items = debt_service.list_debt_items(db, owner_a, org_a.id, limit=2, offset=0)
            assert len(all_items.items) == 2
            assert all_items.total == sum2.total_open_items

            gap_items = debt_service.list_debt_items(db, owner_a, org_a.id, category=DebtCategory.documentation_gap, search="Security Policy")
            assert gap_items.total == 1
            gap_debt_id = gap_items.items[0].id

            # 5. Remediation guard: cannot artificially resolve while underlying issue persists (409)
            with pytest.raises(Exception) as exc_409:
                debt_service.update_debt_remediation(
                    db, owner_a, org_a.id, gap_debt_id, DebtRemediationRequest(status=DebtStatus.resolved)
                )
            assert "409" in str(exc_409.value)

            # Assign + fix underlying gap -> resolve succeeds + audit history recorded
            assigned = debt_service.assign_debt_item(
                db, owner_a, org_a.id, gap_debt_id, DebtAssignRequest(assignee_user_id=owner_a.id, notes="Owner assigned")
            )
            assert assigned.status == DebtStatus.in_progress
            assert assigned.assigned_to == owner_a.id

            db.execute(
                text("UPDATE public.knowledge_gaps SET status = 'resolved' WHERE id = :gid AND org_id = :o"),
                {"gid": str(gap_id), "o": str(org_a.id)},
            )
            resolved = debt_service.update_debt_remediation(
                db, owner_a, org_a.id, gap_debt_id, DebtRemediationRequest(status=DebtStatus.resolved, notes="Gap fixed")
            )
            assert resolved.status == DebtStatus.resolved
            assert len(resolved.history) >= 2

            # 6. Viewer RBAC (403 on write, allowed read) & Cross-org RLS (404)
            switch_user(viewer_a)
            assert debt_service.get_debt_summary(db, viewer_a, org_a.id).total_open_items >= 1
            with pytest.raises(Exception) as exc_v:
                debt_service.recalculate_debt(db, viewer_a, org_a.id, DebtRecalculateRequest())
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                debt_service.get_debt_summary(db, other_b, org_a.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
