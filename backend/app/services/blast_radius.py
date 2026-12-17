import json
from typing import List
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.blast_radius import (
    BlastRadiusAnalysisResponse,
    DependencyCreateRequest,
    DependencyEdgeResponse,
    DependencyType,
    DiscoveredCandidate,
    ImpactedClaimItem,
    ImpactedContradictionItem,
    ImpactedDocumentItem,
    ImpactLevel,
)
from app.services.orgs import get_organization


def _require_editor(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only editors, admins, or owners can modify claim dependencies.",
        )


def list_dependencies(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID | None = None
) -> List[DependencyEdgeResponse]:
    get_organization(db, user, org_id)
    query = """
        SELECT d.id, d.from_claim_id, cf.claim_key AS from_claim_key,
               d.to_claim_id, ct.claim_key AS to_claim_key,
               d.dependency_type, d.notes, d.created_at
        FROM public.claim_dependencies d
        JOIN public.claims cf ON cf.id = d.from_claim_id
        JOIN public.claims ct ON ct.id = d.to_claim_id
        WHERE d.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if claim_id is not None:
        query += " AND (d.from_claim_id = :cid OR d.to_claim_id = :cid)"
        params["cid"] = str(claim_id)
    query += " ORDER BY d.created_at DESC"
    rows = db.execute(text(query), params).mappings().all()
    return [DependencyEdgeResponse(**r) for r in rows]


def create_dependency(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: DependencyCreateRequest
) -> DependencyEdgeResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    if payload.from_claim_id == payload.to_claim_id:
        raise HTTPException(status_code=400, detail="A claim cannot depend on itself.")

    count = db.execute(
        text(
            "SELECT count(*) FROM public.claims WHERE org_id = :org_id AND id = ANY(CAST(:ids AS uuid[]))"
        ),
        {"org_id": str(org_id), "ids": [str(payload.from_claim_id), str(payload.to_claim_id)]},
    ).scalar()
    if count != 2:
        raise HTTPException(status_code=404, detail="One or both claims were not found in this organization.")

    dep_id = uuid4()
    try:
        db.execute(
            text(
                """
                INSERT INTO public.claim_dependencies (id, org_id, from_claim_id, to_claim_id, dependency_type, notes)
                VALUES (:id, :org_id, :f, :t, CAST(:dt AS public.dependency_type), :notes)
                """
            ),
            {
                "id": str(dep_id),
                "org_id": str(org_id),
                "f": str(payload.from_claim_id),
                "t": str(payload.to_claim_id),
                "dt": payload.dependency_type.value,
                "notes": payload.notes.strip() if payload.notes else None,
            },
        )
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="This dependency relationship already exists.") from exc

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'dependency_created', 'claim', :cid, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "cid": str(payload.from_claim_id),
            "meta": json.dumps(
                {
                    "to_claim_id": str(payload.to_claim_id),
                    "dependency_type": payload.dependency_type.value,
                }
            ),
        },
    )

    row = (
        db.execute(
            text(
                """
                SELECT d.id, d.from_claim_id, cf.claim_key AS from_claim_key,
                       d.to_claim_id, ct.claim_key AS to_claim_key,
                       d.dependency_type, d.notes, d.created_at
                FROM public.claim_dependencies d
                JOIN public.claims cf ON cf.id = d.from_claim_id
                JOIN public.claims ct ON ct.id = d.to_claim_id
                WHERE d.id = :id
                """
            ),
            {"id": str(dep_id)},
        )
        .mappings()
        .one()
    )
    return DependencyEdgeResponse(**row)


def delete_dependency(db: Session, user: AuthenticatedUser, org_id: UUID, dep_id: UUID) -> None:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    deleted = db.execute(
        text("DELETE FROM public.claim_dependencies WHERE id = :id AND org_id = :org_id RETURNING id"),
        {"id": str(dep_id), "org_id": str(org_id)},
    ).scalar()
    if not deleted:
        raise HTTPException(status_code=404, detail="Dependency not found.")


def discover_potential_dependencies(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID
) -> List[DiscoveredCandidate]:
    """Discover explainable potential dependencies from stored data (shared subject/predicate or shared document)."""
    get_organization(db, user, org_id)
    root = (
        db.execute(
            text(
                """
                SELECT c.id, c.claim_key, cv.subject, cv.predicate, cv.id AS cv_id
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.id = :cid AND c.org_id = :org_id
                """
            ),
            {"cid": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not root:
        raise HTTPException(status_code=404, detail="Claim not found.")

    existing_targets = set(
        db.execute(
            text(
                "SELECT to_claim_id FROM public.claim_dependencies WHERE org_id = :org_id AND from_claim_id = :cid"
            ),
            {"org_id": str(org_id), "cid": str(claim_id)},
        ).scalars().all()
    )

    candidates: List[DiscoveredCandidate] = []
    seen_targets = set(existing_targets)

    # 1. Shared normalized subject + predicate
    if root["subject"] and root["predicate"]:
        rows = (
            db.execute(
                text(
                    """
                    SELECT c.id, c.claim_key, cv.statement
                    FROM public.claims c
                    JOIN public.claim_versions cv ON cv.id = c.current_version_id
                    WHERE c.org_id = :org_id
                      AND c.id <> :cid
                      AND lower(cv.subject) = lower(:subj)
                      AND lower(cv.predicate) = lower(:pred)
                    """
                ),
                {"org_id": str(org_id), "cid": str(claim_id), "subj": root["subject"], "pred": root["predicate"]},
            )
            .mappings()
            .all()
        )
        for r in rows:
            if r["id"] not in seen_targets:
                seen_targets.add(r["id"])
                candidates.append(
                    DiscoveredCandidate(
                        from_claim_id=root["id"],
                        from_claim_key=root["claim_key"],
                        to_claim_id=r["id"],
                        to_claim_key=r["claim_key"],
                        to_statement=r["statement"],
                        suggested_type=DependencyType.constrains,
                        reason=f"Shares subject '{root['subject']}' and predicate '{root['predicate']}'.",
                    )
                )

    # 2. Shared source document
    doc_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT c2.id, c2.claim_key, cv2.statement, doc.title AS doc_title
                FROM public.evidence_spans es1
                JOIN public.document_versions dv1 ON dv1.id = es1.document_version_id
                JOIN public.documents doc ON doc.id = dv1.document_id
                JOIN public.document_versions dv2 ON dv2.document_id = doc.id
                JOIN public.evidence_spans es2 ON es2.document_version_id = dv2.id
                JOIN public.claim_versions cv2 ON cv2.id = es2.claim_version_id
                JOIN public.claims c2 ON c2.current_version_id = cv2.id
                WHERE es1.claim_version_id = :cv_id
                  AND es1.org_id = :org_id
                  AND c2.org_id = :org_id
                  AND c2.id <> :cid
                """
            ),
            {"cv_id": str(root["cv_id"]), "org_id": str(org_id), "cid": str(claim_id)},
        )
        .mappings()
        .all()
    )
    for r in doc_rows:
        if r["id"] not in seen_targets:
            seen_targets.add(r["id"])
            candidates.append(
                DiscoveredCandidate(
                    from_claim_id=root["id"],
                    from_claim_key=root["claim_key"],
                    to_claim_id=r["id"],
                    to_claim_key=r["claim_key"],
                    to_statement=r["statement"],
                    suggested_type=DependencyType.derived_from,
                    reason=f"Co-located in source document '{r['doc_title']}'.",
                )
            )

    return candidates


def analyze_blast_radius(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID, max_depth: int = 8
) -> BlastRadiusAnalysisResponse:
    get_organization(db, user, org_id)
    root = (
        db.execute(
            text(
                """
                SELECT c.id, c.claim_key, c.lifecycle_status, cv.id AS cv_id, cv.statement
                FROM public.claims c
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.id = :cid AND c.org_id = :org_id
                """
            ),
            {"cid": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not root:
        raise HTTPException(status_code=404, detail="Claim not found.")

    # 1. Confirmed Direct (depth=1) & Indirect (depth>=2) via PostgreSQL blast_radius()
    br_rows = (
        db.execute(
            text(
                """
                SELECT br.claim_id, c.claim_key, cv.statement, c.lifecycle_status,
                       br.depth, br.via_type, p.email AS owner_email, p.full_name AS owner_name,
                       d.notes AS edge_notes
                FROM public.blast_radius(:cid, :depth) br
                JOIN public.claims c ON c.id = br.claim_id AND c.org_id = :org_id
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                LEFT JOIN public.profiles p ON p.id = cv.owner_id
                LEFT JOIN public.claim_dependencies d
                  ON d.org_id = :org_id AND d.to_claim_id = br.claim_id AND d.dependency_type = br.via_type
                ORDER BY br.depth ASC, c.claim_key ASC
                """
            ),
            {"cid": str(claim_id), "depth": max_depth, "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    impacted_claims: List[ImpactedClaimItem] = []
    seen_claim_ids = {root["id"]}

    for r in br_rows:
        if r["claim_id"] in seen_claim_ids:
            continue
        seen_claim_ids.add(r["claim_id"])
        depth = int(r["depth"])
        level = ImpactLevel.direct if depth == 1 else ImpactLevel.indirect
        note_suffix = f" ({r['edge_notes']})" if r["edge_notes"] else ""
        explanation = (
            f"Direct dependency via '{r['via_type']}' from {root['claim_key']}{note_suffix}."
            if depth == 1
            else f"Indirect transitive impact at depth {depth} via '{r['via_type']}'{note_suffix}."
        )
        impacted_claims.append(
            ImpactedClaimItem(
                claim_id=r["claim_id"],
                claim_key=r["claim_key"],
                statement=r["statement"],
                lifecycle_status=r["lifecycle_status"],
                impact_level=level,
                confirmed=True,
                depth=depth,
                via_type=r["via_type"],
                explanation=explanation,
                owner_email=r["owner_email"],
                owner_name=r["owner_name"],
            )
        )

    # 2. Potential (unconfirmed) impacts discovered strictly from stored data
    potential_candidates = discover_potential_dependencies(db, user, org_id, claim_id)
    for cand in potential_candidates:
        if cand.to_claim_id in seen_claim_ids:
            continue
        seen_claim_ids.add(cand.to_claim_id)
        meta = (
            db.execute(
                text(
                    """
                    SELECT c.lifecycle_status, p.email AS owner_email, p.full_name AS owner_name
                    FROM public.claims c
                    LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                    LEFT JOIN public.profiles p ON p.id = cv.owner_id
                    WHERE c.id = :cid
                    """
                ),
                {"cid": str(cand.to_claim_id)},
            )
            .mappings()
            .first()
        )
        impacted_claims.append(
            ImpactedClaimItem(
                claim_id=cand.to_claim_id,
                claim_key=cand.to_claim_key,
                statement=cand.to_statement,
                lifecycle_status=meta["lifecycle_status"] if meta else "proposed",
                impact_level=ImpactLevel.potential,
                confirmed=False,
                depth=1,
                via_type=None,
                explanation=f"Potential impact (unconfirmed): {cand.reason}",
                owner_email=meta["owner_email"] if meta else None,
                owner_name=meta["owner_name"] if meta else None,
            )
        )

    # 3. Edges among confirmed claims
    confirmed_ids = [str(root["id"])] + [str(c.claim_id) for c in impacted_claims if c.confirmed]
    edge_rows = (
        db.execute(
            text(
                """
                SELECT d.id, d.from_claim_id, cf.claim_key AS from_claim_key,
                       d.to_claim_id, ct.claim_key AS to_claim_key,
                       d.dependency_type, d.notes, d.created_at
                FROM public.claim_dependencies d
                JOIN public.claims cf ON cf.id = d.from_claim_id
                JOIN public.claims ct ON ct.id = d.to_claim_id
                WHERE d.org_id = :org_id
                  AND d.from_claim_id = ANY(CAST(:cids AS uuid[]))
                  AND d.to_claim_id = ANY(CAST(:cids AS uuid[]))
                """
            ),
            {"org_id": str(org_id), "cids": confirmed_ids},
        )
        .mappings()
        .all()
    )
    edges = [DependencyEdgeResponse(**e) for e in edge_rows]

    # 4. Related documents (evidence spans on root + confirmed impacted claims)
    doc_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT doc.id AS document_id, doc.title, doc.source_type,
                       string_agg(DISTINCT c.claim_key, ', ' ORDER BY c.claim_key) AS claim_keys
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                JOIN public.evidence_spans es ON es.claim_version_id = cv.id
                JOIN public.document_versions dv ON dv.id = es.document_version_id
                JOIN public.documents doc ON doc.id = dv.document_id
                WHERE c.org_id = :org_id AND c.id = ANY(CAST(:cids AS uuid[]))
                GROUP BY doc.id, doc.title, doc.source_type
                """
            ),
            {"org_id": str(org_id), "cids": confirmed_ids},
        )
        .mappings()
        .all()
    )
    impacted_documents = [
        ImpactedDocumentItem(
            document_id=d["document_id"],
            title=d["title"],
            source_type=d["source_type"],
            relation_reason=f"Source evidence for {d['claim_keys']}",
        )
        for d in doc_rows
    ]

    # 5. Related contradictions involving root or confirmed impacted claims
    con_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT x.id AS contradiction_id,
                       ca.claim_key AS claim_a_key, cb.claim_key AS claim_b_key,
                       x.contradiction_type, x.severity, x.status, x.description
                FROM public.contradictions x
                JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
                JOIN public.claims ca ON ca.id = cva.claim_id
                JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
                JOIN public.claims cb ON cb.id = cvb.claim_id
                WHERE x.org_id = :org_id
                  AND (ca.id = ANY(CAST(:cids AS uuid[])) OR cb.id = ANY(CAST(:cids AS uuid[])))
                """
            ),
            {"org_id": str(org_id), "cids": confirmed_ids},
        )
        .mappings()
        .all()
    )
    related_contradictions = [ImpactedContradictionItem(**c) for c in con_rows]

    owners = sorted({c.owner_email for c in impacted_claims if c.owner_email})

    return BlastRadiusAnalysisResponse(
        root_claim_id=root["id"],
        root_claim_key=root["claim_key"],
        root_statement=root["statement"],
        root_lifecycle_status=root["lifecycle_status"],
        max_depth=max_depth,
        impacted_claims=impacted_claims,
        edges=edges,
        impacted_documents=impacted_documents,
        related_contradictions=related_contradictions,
        responsible_owners=owners,
    )
