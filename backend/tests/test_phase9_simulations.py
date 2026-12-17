from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.blast_radius import DependencyCreateRequest, DependencyType
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.lineage import (
    DecisionCreateRequest,
    DecisionEntityType,
    DecisionLinkCreateRequest,
    DecisionRelation,
    DecisionStatus,
)
from app.schemas.orgs import OrgCreateRequest
from app.schemas.simulations import (
    SimulationAction,
    SimulationChangeInput,
    SimulationCreateRequest,
    SimulationDecisionRequest,
)
from app.services import blast_radius as br_service
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services import lineage as lineage_service
from app.services import orgs as org_service
from app.services import simulations as sim_service

client = TestClient(app)


def test_simulations_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/simulations").status_code == 401
    assert client.post(
        f"/api/v1/orgs/{org_id}/simulations",
        json={"name": "Sim", "changes": [{"action": "modify_claim"}]},
    ).status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/simulations/{uuid4()}/run").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/simulations/{uuid4()}/approve", json={}).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase9_simulation_impacts_contradictions_approval_and_rls_rollback():
    owner_a = AuthenticatedUser(id=uuid4(), email="sim-owner@example.com", full_name="Sim Owner")
    editor_a = AuthenticatedUser(id=uuid4(), email="sim-editor@example.com", full_name="Sim Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="sim-viewer@example.com", full_name="Sim Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="sim-other@example.com", full_name="Sim Other")

    doc_bytes = (
        b"C1: Standard refund window is 7 days.\n"
        b"C2: Billing SLA depends on refund window.\n"
        b"C3: Partner refund agreement matches 7 days.\n"
    )

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            for u in (owner_a, editor_a, viewer_a, other_b):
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
                db, owner_a, OrgCreateRequest(name="Sim Org A", slug=f"sim-org-{uuid4().hex[:8]}")
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'editor')"),
                {"o": str(org_a.id), "u": str(editor_a.id)},
            )
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            up = doc_service.upload_document(db, owner_a, org_a.id, "sim-policy.txt", doc_bytes)
            txt = doc_bytes.decode().strip()

            def _mk(substr: str, subj: str, pred: str, val: str | None, unit: str | None, scope: str | None):
                s = txt.index(substr)
                return claim_service.create_claim(
                    db, owner_a, org_a.id,
                    ClaimCreateRequest(
                        statement=substr, claim_kind=ClaimKind.policy, confidence=0.95,
                        subject=subj, predicate=pred, value=val, unit=unit, condition_scope=scope,
                        document_version_id=up.version.id, char_start=s, char_end=s + len(substr),
                        excerpt=substr, lifecycle_status=ClaimLifecycleStatus.active,
                    ),
                )

            c1 = _mk("C1: Standard refund window is 7 days.", "Refund", "refund_window", "7", "days", "standard")
            c2 = _mk("C2: Billing SLA depends on refund window.", "Billing", "sla", None, None, None)
            c3 = _mk("C3: Partner refund agreement matches 7 days.", "Refund", "refund_window", "7", "days", "standard")

            br_service.create_dependency(
                db, owner_a, org_a.id,
                DependencyCreateRequest(from_claim_id=c1.id, to_claim_id=c2.id, dependency_type=DependencyType.impacts),
            )
            d1 = lineage_service.create_decision(
                db, owner_a, org_a.id,
                DecisionCreateRequest(title="Keep 7-day refund baseline", status=DecisionStatus.approved),
            )
            lineage_service.add_decision_link(
                db, owner_a, org_a.id, d1.id,
                DecisionLinkCreateRequest(entity_type=DecisionEntityType.claim, entity_id=c1.id, relation=DecisionRelation.based_on),
            )

            # Editor creates and runs simulation (7 days -> 14 days)
            switch_user(editor_a)
            sim = sim_service.create_simulation(
                db, editor_a, org_a.id,
                SimulationCreateRequest(
                    name="Extend refund to 14 days",
                    changes=[
                        SimulationChangeInput(
                            action=SimulationAction.modify_claim,
                            claim_id=c1.id,
                            proposed_value="14",
                            proposed_unit="days",
                            proposed_statement="C1: Standard refund window is 14 days.",
                        )
                    ],
                ),
            )
            ran = sim_service.run_simulation(db, editor_a, org_a.id, sim.id)
            assert ran.status.value == "completed"
            explanations = " | ".join(i.explanation for i in ran.deterministic_impacts)
            assert "C2" in explanations or any(i.affected_claim_id == c2.id for i in ran.deterministic_impacts)
            assert any(i.affected_decision_id == d1.id for i in ran.deterministic_impacts)
            assert "POTENTIAL CONTRADICTION" in explanations

            # Live C1 must NOT be modified before approval
            live_c1 = claim_service.get_claim_detail(db, editor_a, org_a.id, c1.id)
            assert live_c1.value == "7"

            # Editor cannot approve (403)
            with pytest.raises(Exception) as exc_ed:
                sim_service.approve_and_apply_simulation(db, editor_a, org_a.id, sim.id, SimulationDecisionRequest())
            assert "403" in str(exc_ed.value)

            # Viewer cannot create (403)
            switch_user(viewer_a)
            with pytest.raises(Exception) as exc_v:
                sim_service.create_simulation(
                    db, viewer_a, org_a.id,
                    SimulationCreateRequest(name="No", changes=[SimulationChangeInput(action=SimulationAction.retire_claim, claim_id=c1.id)]),
                )
            assert "403" in str(exc_v.value)

            # Owner approves & applies -> creates C1 v2 (14 days) + links to D1 + audit log
            switch_user(owner_a)
            applied = sim_service.approve_and_apply_simulation(
                db, owner_a, org_a.id, sim.id,
                SimulationDecisionRequest(reason="Approved by leadership", link_decision_id=d1.id),
            )
            assert applied.status.value == "archived"
            updated_c1 = claim_service.get_claim_detail(db, owner_a, org_a.id, c1.id)
            assert updated_c1.value == "14"
            assert updated_c1.version_count == 2

            lin = lineage_service.get_decision_lineage(db, owner_a, org_a.id, d1.id)
            assert any(l.entity_type.value == "simulation" and l.entity_id == sim.id for l in lin.decision.links)

            # Cross-org RLS isolation (404)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_o:
                sim_service.get_simulation_detail(db, other_b, org_a.id, sim.id)
            assert "404" in str(exc_o.value)
        finally:
            db.close()
            tx.rollback()
