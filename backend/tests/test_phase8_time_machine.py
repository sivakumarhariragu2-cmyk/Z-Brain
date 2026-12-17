from datetime import date, datetime, timezone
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
    ClaimVersionCreateRequest,
)
from app.schemas.orgs import OrgCreateRequest
from app.schemas.time_machine import HistoricalAskRequest
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import orgs as org_service
from app.services import time_machine as tm_service

client = TestClient(app)


def test_time_machine_endpoints_require_auth():
    org_id = uuid4()
    now_iso = datetime.now(timezone.utc).isoformat()
    assert client.get(f"/api/v1/orgs/{org_id}/time-machine/snapshot?as_of={now_iso}").status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/time-machine/claims/{uuid4()}/history").status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/time-machine/documents/{uuid4()}/history").status_code == 401
    assert client.get(f"/api/v1/orgs/{org_id}/time-machine/compare?from={now_iso}&to={now_iso}").status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/time-machine/ask",
        json={"question": "test", "as_of": now_iso},
    ).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase8_time_machine_no_future_leakage_and_rls_rollback():
    editor_a = AuthenticatedUser(id=uuid4(), email="tm-editor@example.com", full_name="TM Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="tm-viewer@example.com", full_name="TM Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="tm-other@example.com", full_name="TM Other")

    doc_bytes = (
        b"Refund v1: Standard refund window is 7 days.\n"
        b"AI Policy: Generative AI tools require security review.\n"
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
                db, editor_a, OrgCreateRequest(name="TM Org A", slug=f"tm-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(db, editor_a, org_a.id, "tm-policy.txt", doc_bytes)
            txt = doc_bytes.decode().strip()

            q1 = "Refund v1: Standard refund window is 7 days."
            s1 = txt.index(q1)
            c1 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q1, claim_kind=ClaimKind.policy, confidence=0.95,
                    subject="Refund", predicate="window", value="7", unit="days",
                    effective_date=date(2025, 1, 1),
                    document_version_id=up.version.id, char_start=s1, char_end=s1 + len(q1),
                    excerpt=q1, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )

            # Ensure t1 is strictly after c1 creation (using distinct historical timestamps)
            t0 = datetime(2025, 1, 15, tzinfo=timezone.utc)
            t1 = datetime(2025, 3, 1, tzinfo=timezone.utc)
            t2_change = datetime(2025, 6, 1, tzinfo=timezone.utc)
            t2 = datetime(2025, 7, 1, tzinfo=timezone.utc)

            db.execute(text("UPDATE public.document_versions SET created_at = :t, valid_from = :t WHERE id = :id"), {"t": t0, "id": str(up.version.id)})
            db.execute(text("UPDATE public.claims SET created_at = :t WHERE id = :id"), {"t": t0, "id": str(c1.id)})
            db.execute(text("UPDATE public.claim_versions SET valid_from = :t, created_at = :t WHERE claim_id = :id"), {"t": t0, "id": str(c1.id)})

            # Future changes at t2_change (after t1): update C1 to v2 (14 days), dispute C1, and add C2
            claim_service.create_claim_version(
                db, editor_a, org_a.id, c1.id,
                ClaimVersionCreateRequest(
                    statement="Refund v2: Standard refund window is 14 days.",
                    claim_kind=ClaimKind.policy, confidence=0.96,
                    subject="Refund", predicate="window", value="14", unit="days",
                    effective_date=date(2025, 6, 1),
                ),
            )
            db.execute(text("UPDATE public.claim_versions SET valid_until = :t WHERE claim_id = :id AND version_number = 1"), {"t": t2_change, "id": str(c1.id)})
            db.execute(text("UPDATE public.claim_versions SET valid_from = :t, created_at = :t WHERE claim_id = :id AND version_number = 2"), {"t": t2_change, "id": str(c1.id)})

            claim_service.transition_claim_lifecycle(
                db, editor_a, org_a.id, c1.id,
                ClaimTransitionRequest(to_status=ClaimLifecycleStatus.disputed, reason="Challenged later"),
            )
            db.execute(text("UPDATE public.claim_lifecycle_events SET occurred_at = :t WHERE claim_id = :id"), {"t": t2_change, "id": str(c1.id)})

            q2 = "AI Policy: Generative AI tools require security review."
            s2 = txt.index(q2)
            c2 = claim_service.create_claim(
                db, editor_a, org_a.id,
                ClaimCreateRequest(
                    statement=q2, claim_kind=ClaimKind.policy, confidence=0.90,
                    document_version_id=up.version.id, char_start=s2, char_end=s2 + len(q2),
                    excerpt=q2, lifecycle_status=ClaimLifecycleStatus.active,
                ),
            )
            db.execute(text("UPDATE public.claims SET created_at = :t WHERE id = :id"), {"t": t2_change, "id": str(c2.id)})
            db.execute(text("UPDATE public.claim_versions SET valid_from = :t, created_at = :t WHERE claim_id = :id"), {"t": t2_change, "id": str(c2.id)})

            # 1. Snapshot at t1 must show C1 v1 (7 days, active) and MUST NOT leak C2
            snap1 = tm_service.get_snapshot(db, editor_a, org_a.id, t1)
            snap1_ids = {item.claim_id for item in snap1.claims}
            assert c1.id in snap1_ids
            assert c2.id not in snap1_ids
            c1_t1 = next(item for item in snap1.claims if item.claim_id == c1.id)
            assert c1_t1.version_number == 1
            assert "7 days" in c1_t1.statement
            assert c1_t1.historical_status == "active"
            assert c1_t1.changed_after_as_of is True
            assert c1_t1.effective_date == date(2025, 1, 1)

            # 2. Historical Q&A at t1 must answer 7 days (not 14) and return insufficient for C2
            ans_ref = tm_service.ask_historical(
                db, editor_a, org_a.id, HistoricalAskRequest(question="What is the refund window?", as_of=t1)
            )
            assert "7 days" in ans_ref.answer_text
            assert "14 days" not in ans_ref.answer_text

            ans_ai = tm_service.ask_historical(
                db, editor_a, org_a.id, HistoricalAskRequest(question="What is the Generative AI policy?", as_of=t1)
            )
            assert ans_ai.insufficient_evidence is True

            # 3. Compare t1 -> t2 shows C1 modified (v1 -> v2) and C2 added
            diff = tm_service.compare_snapshots(db, editor_a, org_a.id, t1, t2)
            assert any(d.claim_id == c1.id and d.to_version_number == 2 for d in diff.modified_claims)
            assert any(d.claim_id == c2.id for d in diff.added_claims)

            # 4. Claim & Document history
            ch = tm_service.get_claim_history(db, editor_a, org_a.id, c1.id)
            assert len(ch.versions) == 2
            dh = tm_service.get_document_history(db, editor_a, org_a.id, up.document.id)
            assert len(dh.versions) == 1

            # 5. Viewer RBAC & Cross-org RLS isolation
            switch_user(viewer_a)
            assert tm_service.get_snapshot(db, viewer_a, org_a.id, t1).claim_count >= 1
            with pytest.raises(Exception) as exc_v:
                tm_service.ask_historical(
                    db, viewer_a, org_a.id, HistoricalAskRequest(question="Refund?", as_of=t1)
                )
            assert "403" in str(exc_v.value)

            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                tm_service.get_snapshot(db, other_b, org_a.id, t1)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
