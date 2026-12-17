import json
from datetime import datetime, timezone
from typing import List
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, get_llm_provider
from app.core.security import AuthenticatedUser
from app.schemas.claims import (
    ClaimKind,
    ClaimLifecycleStatus,
    ClaimTransitionRequest,
    ClaimVersionCreateRequest,
)
from app.schemas.simulations import (
    SimulationAction,
    SimulationChangeResponse,
    SimulationCreateRequest,
    SimulationDecisionRequest,
    SimulationDetailResponse,
    SimulationImpactResponse,
    SimulationSummary,
)
from app.services import blast_radius as br_service
from app.services import claims as claim_service
from app.services.contradictions import _evaluate_deterministic_pair
from app.services.orgs import ensure_profile, get_organization


def _require_editor(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Editor role or higher required.")


def _require_approver(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners or admins can approve or reject simulations.",
        )


def list_simulations(db: Session, user: AuthenticatedUser, org_id: UUID) -> List[SimulationSummary]:
    get_organization(db, user, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT s.id, s.org_id, s.name, s.description, s.status,
                       s.baseline_as_of, s.created_at, s.completed_at,
                       (SELECT count(*) FROM public.simulation_changes sc WHERE sc.simulation_id = s.id) AS change_count,
                       (SELECT count(*) FROM public.simulation_impacts si WHERE si.simulation_id = s.id) AS impact_count
                FROM public.simulations s
                WHERE s.org_id = :org_id
                ORDER BY s.created_at DESC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return [SimulationSummary(**r) for r in rows]


def create_simulation(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: SimulationCreateRequest
) -> SimulationDetailResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)

    sim_id = uuid4()
    baseline = payload.baseline_as_of or datetime.now(timezone.utc)
    db.execute(
        text(
            """
            INSERT INTO public.simulations (id, org_id, name, description, status, baseline_as_of, created_by)
            VALUES (:id, :org_id, :name, :desc, 'draft', :baseline, :uid)
            """
        ),
        {
            "id": str(sim_id),
            "org_id": str(org_id),
            "name": payload.name.strip(),
            "desc": payload.description.strip() if payload.description else None,
            "baseline": baseline,
            "uid": str(user.id),
        },
    )

    for idx, ch in enumerate(payload.changes):
        if ch.claim_id is not None:
            found = db.execute(
                text("SELECT 1 FROM public.claims WHERE id = :cid AND org_id = :org_id"),
                {"cid": str(ch.claim_id), "org_id": str(org_id)},
            ).scalar()
            if not found:
                raise HTTPException(status_code=404, detail=f"Target claim {ch.claim_id} not found in organization.")

        ch_payload = {
            "proposed_statement": ch.proposed_statement,
            "proposed_value": ch.proposed_value,
            "proposed_unit": ch.proposed_unit,
            "proposed_scope": ch.proposed_scope,
            "proposed_effective_date": ch.proposed_effective_date.isoformat() if ch.proposed_effective_date else None,
            "notes": ch.notes,
        }
        db.execute(
            text(
                """
                INSERT INTO public.simulation_changes (org_id, simulation_id, action, claim_id, payload, sort_order)
                VALUES (:org_id, :sim_id, CAST(:act AS public.simulation_action), :cid, CAST(:payload AS jsonb), :ord)
                """
            ),
            {
                "org_id": str(org_id),
                "sim_id": str(sim_id),
                "act": ch.action.value,
                "cid": str(ch.claim_id) if ch.claim_id else None,
                "payload": json.dumps(ch_payload),
                "ord": idx,
            },
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'simulation_created', 'simulation', :sid, CAST(:meta AS jsonb))"
        ),
        {"org_id": str(org_id), "actor_id": str(user.id), "sid": str(sim_id), "meta": json.dumps({"name": payload.name})},
    )
    return get_simulation_detail(db, user, org_id, sim_id)


def get_simulation_detail(
    db: Session, user: AuthenticatedUser, org_id: UUID, sim_id: UUID
) -> SimulationDetailResponse:
    get_organization(db, user, org_id)
    s_row = (
        db.execute(
            text(
                """
                SELECT s.id, s.org_id, s.name, s.description, s.status,
                       s.baseline_as_of, s.created_at, s.completed_at,
                       (SELECT count(*) FROM public.simulation_changes sc WHERE sc.simulation_id = s.id) AS change_count,
                       (SELECT count(*) FROM public.simulation_impacts si WHERE si.simulation_id = s.id) AS impact_count
                FROM public.simulations s
                WHERE s.id = :id AND s.org_id = :org_id
                """
            ),
            {"id": str(sim_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not s_row:
        raise HTTPException(status_code=404, detail="Simulation not found.")

    ch_rows = (
        db.execute(
            text(
                """
                SELECT sc.id, sc.action, sc.claim_id, c.claim_key,
                       cv.statement AS current_statement, cv.value AS current_value, cv.unit AS current_unit,
                       sc.payload, sc.sort_order
                FROM public.simulation_changes sc
                LEFT JOIN public.claims c ON c.id = sc.claim_id
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE sc.simulation_id = :sid AND sc.org_id = :org_id
                ORDER BY sc.sort_order ASC
                """
            ),
            {"sid": str(sim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    changes = [SimulationChangeResponse(**r) for r in ch_rows]

    imp_rows = (
        db.execute(
            text(
                """
                SELECT si.id, si.affected_claim_id, c.claim_key AS affected_claim_key,
                       si.affected_decision_id, d.title AS affected_decision_title,
                       si.impact_severity, si.explanation
                FROM public.simulation_impacts si
                LEFT JOIN public.claims c ON c.id = si.affected_claim_id
                LEFT JOIN public.decisions d ON d.id = si.affected_decision_id
                WHERE si.simulation_id = :sid AND si.org_id = :org_id
                ORDER BY si.created_at ASC
                """
            ),
            {"sid": str(sim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    deterministic: List[SimulationImpactResponse] = []
    ai_suggestions: List[SimulationImpactResponse] = []
    for ir in imp_rows:
        is_ai = ir["explanation"].startswith("[AI SUGGESTION]")
        item = SimulationImpactResponse(**ir, is_ai_suggestion=is_ai)
        if is_ai:
            ai_suggestions.append(item)
        else:
            deterministic.append(item)

    doc_titles: List[str] = []
    for ch in changes:
        if ch.claim_id:
            try:
                br = br_service.analyze_blast_radius(db, user, org_id, ch.claim_id)
                for d in br.impacted_documents:
                    if d.title not in doc_titles:
                        doc_titles.append(d.title)
            except HTTPException:
                pass

    return SimulationDetailResponse(
        **s_row,
        changes=changes,
        deterministic_impacts=deterministic,
        ai_suggestions=ai_suggestions,
        impacted_documents=doc_titles,
    )


def run_simulation(
    db: Session, user: AuthenticatedUser, org_id: UUID, sim_id: UUID
) -> SimulationDetailResponse:
    """Deterministically evaluate Blast Radius, Decisions, and potential contradictions without modifying live claims."""
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    detail = get_simulation_detail(db, user, org_id, sim_id)

    db.execute(
        text("UPDATE public.simulations SET status = 'running' WHERE id = :id AND org_id = :org_id"),
        {"id": str(sim_id), "org_id": str(org_id)},
    )
    db.execute(
        text("DELETE FROM public.simulation_impacts WHERE simulation_id = :id AND org_id = :org_id"),
        {"id": str(sim_id), "org_id": str(org_id)},
    )

    org_claims = (
        db.execute(
            text(
                """
                SELECT c.id AS claim_id, c.claim_key, cv.subject, cv.predicate,
                       cv.value, cv.unit, cv.condition_scope, cv.effective_date, cv.statement
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.org_id = :org_id AND c.lifecycle_status NOT IN ('retired', 'superseded', 'expired')
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    for ch in detail.changes:
        if ch.claim_id:
            # 1. Blast Radius (direct/indirect claims + decisions)
            br = br_service.analyze_blast_radius(db, user, org_id, ch.claim_id)
            for imp in br.impacted_claims:
                sev = "high" if imp.impact_level.value == "direct" else ("medium" if imp.confirmed else "low")
                db.execute(
                    text(
                        """
                        INSERT INTO public.simulation_impacts (
                            org_id, simulation_id, affected_claim_id, impact_severity, explanation
                        )
                        VALUES (:org_id, :sid, :cid, CAST(:sev AS public.contradiction_severity), :exp)
                        """
                    ),
                    {
                        "org_id": str(org_id),
                        "sid": str(sim_id),
                        "cid": str(imp.claim_id),
                        "sev": sev,
                        "exp": f"[DETERMINISTIC - {imp.impact_level.value.upper()}] {imp.explanation}",
                    },
                )

            # 2. Affected Decisions via decision_links
            dec_rows = (
                db.execute(
                    text(
                        """
                        SELECT DISTINCT d.id, d.title, d.status
                        FROM public.decision_links dl
                        JOIN public.decisions d ON d.id = dl.decision_id
                        WHERE dl.org_id = :org_id AND dl.entity_type = 'claim' AND dl.entity_id = :cid
                        """
                    ),
                    {"org_id": str(org_id), "cid": str(ch.claim_id)},
                )
                .mappings()
                .all()
            )
            for dr in dec_rows:
                db.execute(
                    text(
                        """
                        INSERT INTO public.simulation_impacts (
                            org_id, simulation_id, affected_claim_id, affected_decision_id, impact_severity, explanation
                        )
                        VALUES (:org_id, :sid, :cid, :did, 'high', :exp)
                        """
                    ),
                    {
                        "org_id": str(org_id),
                        "sid": str(sim_id),
                        "cid": str(ch.claim_id),
                        "did": str(dr["id"]),
                        "exp": f"[DETERMINISTIC - DECISION] Decision '{dr['title']}' ({dr['status']}) depends on {ch.claim_key}.",
                    },
                )

            # 3. Potential Contradictions caused by proposed value/unit/scope
            base = next((dict(r) for r in org_claims if r["claim_id"] == ch.claim_id), None)
            if base and ch.action == SimulationAction.modify_claim:
                simulated_claim = dict(base)
                if ch.payload.get("proposed_value") is not None:
                    simulated_claim["value"] = ch.payload["proposed_value"]
                if ch.payload.get("proposed_unit") is not None:
                    simulated_claim["unit"] = ch.payload["proposed_unit"]
                if ch.payload.get("proposed_scope") is not None:
                    simulated_claim["condition_scope"] = ch.payload["proposed_scope"]

                for other in org_claims:
                    if other["claim_id"] == ch.claim_id:
                        continue
                    det = _evaluate_deterministic_pair(simulated_claim, dict(other))
                    if det is not None:
                        ctype, sev, desc, _ = det
                        db.execute(
                            text(
                                """
                                INSERT INTO public.simulation_impacts (
                                    org_id, simulation_id, affected_claim_id, impact_severity, explanation
                                )
                                VALUES (:org_id, :sid, :cid, CAST(:sev AS public.contradiction_severity), :exp)
                                """
                            ),
                            {
                                "org_id": str(org_id),
                                "sid": str(sim_id),
                                "cid": str(other["claim_id"]),
                                "sev": sev,
                                "exp": f"[DETERMINISTIC - POTENTIAL CONTRADICTION ({ctype.value})] With {other['claim_key']}: {desc}",
                            },
                        )

    # 4. Optional AI-assisted explanation (clearly tagged [AI SUGGESTION])
    try:
        llm = get_llm_provider()
        summary_lines = [
            f"{c.action.value} {c.claim_key or ''}: {c.current_value or ''} -> {c.payload.get('proposed_value') or c.payload.get('proposed_statement') or ''}"
            for c in detail.changes
        ]
        ai_out = llm.generate_json(
            'Return ONLY JSON: {"suggestions": ["..."]} with 1-3 concise operational/workflow risk notes.',
            "Proposed policy simulation changes:\n" + "\n".join(summary_lines),
        )
        for sug in (ai_out.get("suggestions") or [])[:3]:
            if isinstance(sug, str) and sug.strip():
                db.execute(
                    text(
                        "INSERT INTO public.simulation_impacts (org_id, simulation_id, impact_severity, explanation) "
                        "VALUES (:org_id, :sid, 'medium', :exp)"
                    ),
                    {"org_id": str(org_id), "sid": str(sim_id), "exp": f"[AI SUGGESTION] {sug.strip()}"},
                )
    except AIProviderError:
        pass

    db.execute(
        text(
            "UPDATE public.simulations SET status = 'completed', completed_at = now() "
            "WHERE id = :id AND org_id = :org_id"
        ),
        {"id": str(sim_id), "org_id": str(org_id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'simulation_run', 'simulation', :sid, '{}'::jsonb)"
        ),
        {"org_id": str(org_id), "actor_id": str(user.id), "sid": str(sim_id)},
    )
    return get_simulation_detail(db, user, org_id, sim_id)


def approve_and_apply_simulation(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    sim_id: UUID,
    payload: SimulationDecisionRequest,
) -> SimulationDetailResponse:
    """Authorized human approval gate: applies simulated changes to live Claim Ledger and logs to audit_logs."""
    get_organization(db, user, org_id)
    _require_approver(db, org_id)
    detail = get_simulation_detail(db, user, org_id, sim_id)
    if detail.status.value != "completed":
        raise HTTPException(
            status_code=400,
            detail="Simulation must be in 'completed' status before approval.",
        )

    for ch in detail.changes:
        if ch.action == SimulationAction.modify_claim and ch.claim_id:
            cur = claim_service.get_claim_detail(db, user, org_id, ch.claim_id)
            cv = cur.current_version
            new_stmt = (
                ch.payload.get("proposed_statement")
                or f"{cur.statement} (Updated: {ch.payload.get('proposed_value', '')} {ch.payload.get('proposed_unit', '')})".strip()
            )
            claim_service.create_claim_version(
                db,
                user,
                org_id,
                ch.claim_id,
                ClaimVersionCreateRequest(
                    statement=new_stmt,
                    claim_kind=cv.claim_kind if cv else ClaimKind.policy,
                    confidence=cv.confidence if cv else 0.9,
                    subject=cv.subject if cv else None,
                    predicate=cv.predicate if cv else None,
                    value=ch.payload.get("proposed_value") or (cv.value if cv else None),
                    unit=ch.payload.get("proposed_unit") or (cv.unit if cv else None),
                    condition_scope=ch.payload.get("proposed_scope") or (cv.condition_scope if cv else None),
                ),
            )
        elif ch.action == SimulationAction.retire_claim and ch.claim_id:
            claim_service.transition_claim_lifecycle(
                db,
                user,
                org_id,
                ch.claim_id,
                ClaimTransitionRequest(to_status=ClaimLifecycleStatus.retired, reason=payload.reason or "Approved via simulation"),
            )

    if payload.link_decision_id:
        db.execute(
            text(
                """
                INSERT INTO public.decision_links (org_id, decision_id, entity_type, entity_id, relation)
                VALUES (:org_id, :did, 'simulation', :sid, 'simulated_by')
                ON CONFLICT (decision_id, entity_type, entity_id, relation) DO NOTHING
                """
            ),
            {"org_id": str(org_id), "did": str(payload.link_decision_id), "sid": str(sim_id)},
        )

    db.execute(
        text("UPDATE public.simulations SET status = 'archived' WHERE id = :id AND org_id = :org_id"),
        {"id": str(sim_id), "org_id": str(org_id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'simulation_approved_and_applied', 'simulation', :sid, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "sid": str(sim_id),
            "meta": json.dumps({"reason": payload.reason, "linked_decision": str(payload.link_decision_id) if payload.link_decision_id else None}),
        },
    )
    return get_simulation_detail(db, user, org_id, sim_id)


def reject_simulation(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    sim_id: UUID,
    payload: SimulationDecisionRequest,
) -> SimulationDetailResponse:
    get_organization(db, user, org_id)
    _require_approver(db, org_id)
    get_simulation_detail(db, user, org_id, sim_id)

    db.execute(
        text("UPDATE public.simulations SET status = 'archived' WHERE id = :id AND org_id = :org_id"),
        {"id": str(sim_id), "org_id": str(org_id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'simulation_rejected', 'simulation', :sid, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "sid": str(sim_id),
            "meta": json.dumps({"reason": payload.reason}),
        },
    )
    return get_simulation_detail(db, user, org_id, sim_id)
