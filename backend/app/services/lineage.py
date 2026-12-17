import json
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.lineage import (
    BlastRadiusNode,
    BlastRadiusResponse,
    ClaimDependencyCreateRequest,
    ClaimDependencyEdge,
    DecisionCreateRequest,
    DecisionLineageResponse,
    DecisionLinkCreateRequest,
    DecisionLinkResponse,
    DecisionResponse,
    DecisionStatusUpdateRequest,
    DecisionTimelineEvent,
    LineageClaimItem,
    LineageContradictionItem,
    LineageDocumentItem,
    LineageReviewItem,
    RelatedDecisionRef,
    RelatedDocumentRef,
)
from app.services.orgs import ensure_profile, get_organization


def _require_editor(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Editor role or higher required.")


def create_dependency(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: ClaimDependencyCreateRequest
) -> ClaimDependencyEdge:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    if payload.from_claim_id == payload.to_claim_id:
        raise HTTPException(status_code=400, detail="Self-dependencies are not allowed.")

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
                "notes": payload.notes,
            },
        )
    except IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Dependency already exists or claim not found.") from exc

    row = (
        db.execute(
            text(
                """
                SELECT d.id, d.from_claim_id, cf.claim_key AS from_claim_key,
                       d.to_claim_id, ct.claim_key AS to_claim_key,
                       d.dependency_type, d.notes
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
    return ClaimDependencyEdge(**row)


def get_blast_radius(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID, max_depth: int = 8
) -> BlastRadiusResponse:
    get_organization(db, user, org_id)
    root = (
        db.execute(
            text(
                """
                SELECT c.id, c.claim_key, cv.statement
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

    impacted_rows = (
        db.execute(
            text(
                """
                SELECT br.claim_id, c.claim_key, cv.statement, c.lifecycle_status,
                       br.depth, br.via_type, p.email AS owner_email
                FROM public.blast_radius(:cid, :depth) br
                JOIN public.claims c ON c.id = br.claim_id AND c.org_id = :org_id
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                LEFT JOIN public.profiles p ON p.id = cv.owner_id
                ORDER BY br.depth ASC, c.claim_key ASC
                """
            ),
            {"cid": str(claim_id), "depth": max_depth, "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    impacted = [BlastRadiusNode(**r) for r in impacted_rows]
    all_claim_ids = [str(claim_id)] + [str(n.claim_id) for n in impacted]

    edge_rows = (
        db.execute(
            text(
                """
                SELECT d.id, d.from_claim_id, cf.claim_key AS from_claim_key,
                       d.to_claim_id, ct.claim_key AS to_claim_key,
                       d.dependency_type, d.notes
                FROM public.claim_dependencies d
                JOIN public.claims cf ON cf.id = d.from_claim_id
                JOIN public.claims ct ON ct.id = d.to_claim_id
                WHERE d.org_id = :org_id
                  AND d.from_claim_id = ANY(CAST(:cids AS uuid[]))
                  AND d.to_claim_id = ANY(CAST(:cids AS uuid[]))
                """
            ),
            {"org_id": str(org_id), "cids": all_claim_ids},
        )
        .mappings()
        .all()
    )
    edges = [ClaimDependencyEdge(**e) for e in edge_rows]

    doc_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT doc.id AS document_id, doc.title
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                JOIN public.evidence_spans es ON es.claim_version_id = cv.id
                JOIN public.document_versions dv ON dv.id = es.document_version_id
                JOIN public.documents doc ON doc.id = dv.document_id
                WHERE c.org_id = :org_id AND c.id = ANY(CAST(:cids AS uuid[]))
                """
            ),
            {"org_id": str(org_id), "cids": all_claim_ids},
        )
        .mappings()
        .all()
    )
    related_docs = [RelatedDocumentRef(**d) for d in doc_rows]

    dec_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT dec.id AS decision_id, dec.title, dec.status
                FROM public.decision_links dl
                JOIN public.decisions dec ON dec.id = dl.decision_id
                WHERE dl.org_id = :org_id
                  AND dl.entity_type = 'claim'
                  AND dl.entity_id = ANY(CAST(:cids AS uuid[]))
                """
            ),
            {"org_id": str(org_id), "cids": all_claim_ids},
        )
        .mappings()
        .all()
    )
    affected_decisions = [RelatedDecisionRef(**d) for d in dec_rows]
    owners = sorted({n.owner_email for n in impacted if n.owner_email})

    return BlastRadiusResponse(
        root_claim_id=root["id"],
        root_claim_key=root["claim_key"],
        root_statement=root["statement"],
        impacted_claims=impacted,
        edges=edges,
        related_documents=related_docs,
        affected_decisions=affected_decisions,
        responsible_owners=owners,
    )


def _load_decision_links(db: Session, org_id: UUID, decision_id: UUID) -> List[DecisionLinkResponse]:
    rows = (
        db.execute(
            text(
                """
                SELECT dl.id, dl.decision_id, dl.entity_type, dl.entity_id, dl.relation, dl.created_at,
                       CASE dl.entity_type
                           WHEN 'claim' THEN (SELECT c.claim_key FROM public.claims c WHERE c.id = dl.entity_id)
                           WHEN 'document' THEN (SELECT d.title FROM public.documents d WHERE d.id = dl.entity_id)
                           WHEN 'simulation' THEN (SELECT s.name FROM public.simulations s WHERE s.id = dl.entity_id)
                           ELSE dl.entity_id::text
                       END AS entity_label
                FROM public.decision_links dl
                WHERE dl.decision_id = :did AND dl.org_id = :org_id
                ORDER BY dl.created_at ASC
                """
            ),
            {"did": str(decision_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return [DecisionLinkResponse(**r) for r in rows]


def list_decisions(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    search: Optional[str] = None,
    d_status: Optional[str] = None,
    decision_type: Optional[str] = None,
) -> List[DecisionResponse]:
    get_organization(db, user, org_id)
    query = """
        SELECT d.id, d.org_id, d.title, d.rationale, d.decision_type, d.status,
               d.decided_at, d.decided_by, p.email AS decided_by_email,
               d.created_at, d.updated_at
        FROM public.decisions d
        LEFT JOIN public.profiles p ON p.id = d.decided_by
        WHERE d.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if search and search.strip():
        query += " AND (d.title ILIKE :search OR d.rationale ILIKE :search)"
        params["search"] = f"%{search.strip()}%"
    if d_status:
        query += " AND d.status = CAST(:status AS public.decision_status)"
        params["status"] = d_status
    if decision_type:
        query += " AND d.decision_type = :dtype"
        params["dtype"] = decision_type
    query += " ORDER BY d.updated_at DESC"
    rows = db.execute(text(query), params).mappings().all()
    return [DecisionResponse(**r, links=_load_decision_links(db, org_id, r["id"])) for r in rows]


def create_decision(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: DecisionCreateRequest
) -> DecisionResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)

    did = uuid4()
    decided_by = str(user.id) if payload.status.value == "approved" else None
    row = (
        db.execute(
            text(
                """
                INSERT INTO public.decisions (
                    id, org_id, title, rationale, decision_type, status,
                    decided_at, decided_by, created_by
                )
                VALUES (
                    :id, :org_id, :title, :rationale, :dtype,
                    CAST(:status AS public.decision_status),
                    CASE WHEN :status = 'approved' THEN now() ELSE NULL END,
                    :decided_by, :created_by
                )
                RETURNING id, org_id, title, rationale, decision_type, status,
                          decided_at, decided_by, created_at, updated_at
                """
            ),
            {
                "id": str(did),
                "org_id": str(org_id),
                "title": payload.title.strip(),
                "rationale": payload.rationale.strip() if payload.rationale else None,
                "dtype": payload.decision_type.value,
                "status": payload.status.value,
                "decided_by": decided_by,
                "created_by": str(user.id),
            },
        )
        .mappings()
        .one()
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'decision_created', 'decision', :did, CAST(:meta AS jsonb))"
        ),
        {"org_id": str(org_id), "actor_id": str(user.id), "did": str(did), "meta": json.dumps({"title": payload.title})},
    )
    return DecisionResponse(**row, decided_by_email=user.email if decided_by else None, links=[])


def _validate_linked_entity(db: Session, org_id: UUID, entity_type: str, entity_id: UUID) -> None:
    table_map = {
        "claim": "public.claims",
        "document": "public.documents",
        "contradiction": "public.contradictions",
        "simulation": "public.simulations",
    }
    tbl = table_map.get(entity_type)
    if not tbl:
        raise HTTPException(status_code=400, detail="Unsupported entity_type.")
    found = db.execute(
        text(f"SELECT 1 FROM {tbl} WHERE id = :eid AND org_id = :org_id"),
        {"eid": str(entity_id), "org_id": str(org_id)},
    ).scalar()
    if not found:
        raise HTTPException(
            status_code=404,
            detail=f"Linked {entity_type} was not found in this organization.",
        )


def add_decision_link(
    db: Session, user: AuthenticatedUser, org_id: UUID, decision_id: UUID, payload: DecisionLinkCreateRequest
) -> DecisionResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    exists = db.execute(
        text("SELECT 1 FROM public.decisions WHERE id = :id AND org_id = :org_id"),
        {"id": str(decision_id), "org_id": str(org_id)},
    ).scalar()
    if not exists:
        raise HTTPException(status_code=404, detail="Decision not found.")

    _validate_linked_entity(db, org_id, payload.entity_type.value, payload.entity_id)

    db.execute(
        text(
            """
            INSERT INTO public.decision_links (org_id, decision_id, entity_type, entity_id, relation)
            VALUES (:org_id, :did, :etype, :eid, :rel)
            ON CONFLICT (decision_id, entity_type, entity_id, relation) DO NOTHING
            """
        ),
        {
            "org_id": str(org_id),
            "did": str(decision_id),
            "etype": payload.entity_type.value,
            "eid": str(payload.entity_id),
            "rel": payload.relation.value,
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'decision_linked', 'decision', :did, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "did": str(decision_id),
            "meta": json.dumps(
                {
                    "linked_type": payload.entity_type.value,
                    "linked_id": str(payload.entity_id),
                    "relation": payload.relation.value,
                }
            ),
        },
    )
    all_decs = list_decisions(db, user, org_id)
    return next(d for d in all_decs if d.id == decision_id)


def update_decision_status(
    db: Session, user: AuthenticatedUser, org_id: UUID, decision_id: UUID, payload: DecisionStatusUpdateRequest
) -> DecisionResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)
    row = (
        db.execute(
            text(
                """
                UPDATE public.decisions
                SET status = CAST(:status AS public.decision_status),
                    decided_at = CASE WHEN :status = 'approved' THEN COALESCE(decided_at, now()) ELSE decided_at END,
                    decided_by = CASE WHEN :status = 'approved' THEN COALESCE(decided_by, :uid) ELSE decided_by END
                WHERE id = :id AND org_id = :org_id
                RETURNING id
                """
            ),
            {"status": payload.status.value, "uid": str(user.id), "id": str(decision_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Decision not found.")
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'decision_status_updated', 'decision', :did, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "did": str(decision_id),
            "meta": json.dumps({"status": payload.status.value}),
        },
    )
    all_decs = list_decisions(db, user, org_id)
    return next(d for d in all_decs if d.id == decision_id)


def get_decision_lineage(
    db: Session, user: AuthenticatedUser, org_id: UUID, decision_id: UUID
) -> DecisionLineageResponse:
    get_organization(db, user, org_id)
    decs = list_decisions(db, user, org_id)
    dec = next((d for d in decs if d.id == decision_id), None)
    if not dec:
        raise HTTPException(status_code=404, detail="Decision not found.")

    ref_time = dec.decided_at or dec.created_at
    supporting_claims: List[LineageClaimItem] = []
    opposing_claims: List[LineageClaimItem] = []
    documents: List[LineageDocumentItem] = []
    contradictions: List[LineageContradictionItem] = []
    has_drift = False

    for link in dec.links:
        stance = "opposing" if link.relation.value in ("conflicts_with", "supersedes") else "supporting"

        if link.entity_type.value == "claim":
            c_row = (
                db.execute(
                    text(
                        """
                        SELECT c.id AS claim_id, c.claim_key, c.lifecycle_status,
                               cv.id AS cv_id, cv.statement, cv.created_at AS version_created_at
                        FROM public.claims c
                        LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                        WHERE c.id = :cid AND c.org_id = :org_id
                        """
                    ),
                    {"cid": str(link.entity_id), "org_id": str(org_id)},
                )
                .mappings()
                .first()
            )
            if not c_row:
                continue
            ev_excerpts = (
                db.execute(
                    text(
                        "SELECT excerpt FROM public.evidence_spans WHERE claim_version_id = :cv_id AND org_id = :org_id"
                    ),
                    {"cv_id": str(c_row["cv_id"]), "org_id": str(org_id)},
                )
                .scalars()
                .all()
                if c_row["cv_id"]
                else []
            )
            is_disp = c_row["lifecycle_status"] == "disputed"
            changed = (
                c_row["lifecycle_status"] in ("superseded", "retired", "expired")
                or (c_row["version_created_at"] is not None and c_row["version_created_at"] > ref_time)
            )
            if is_disp or changed:
                has_drift = True
            item = LineageClaimItem(
                claim_id=c_row["claim_id"],
                claim_key=c_row["claim_key"],
                statement=c_row["statement"],
                lifecycle_status=c_row["lifecycle_status"],
                relation=link.relation,
                stance=stance,
                is_disputed=is_disp,
                changed_since_decision=changed,
                evidence_excerpts=list(ev_excerpts),
            )
            if stance == "opposing":
                opposing_claims.append(item)
            else:
                supporting_claims.append(item)

        elif link.entity_type.value == "document":
            d_row = (
                db.execute(
                    text(
                        "SELECT id AS document_id, title, status, updated_at FROM public.documents "
                        "WHERE id = :did AND org_id = :org_id"
                    ),
                    {"did": str(link.entity_id), "org_id": str(org_id)},
                )
                .mappings()
                .first()
            )
            if d_row:
                doc_changed = d_row["updated_at"] > ref_time
                if doc_changed:
                    has_drift = True
                documents.append(
                    LineageDocumentItem(
                        document_id=d_row["document_id"],
                        title=d_row["title"],
                        status=d_row["status"],
                        relation=link.relation,
                        stance=stance,
                        changed_since_decision=doc_changed,
                    )
                )

        elif link.entity_type.value == "contradiction":
            x_row = (
                db.execute(
                    text(
                        """
                        SELECT x.id AS contradiction_id, ca.claim_key AS claim_a_key,
                               cb.claim_key AS claim_b_key, x.contradiction_type,
                               x.status, x.description
                        FROM public.contradictions x
                        JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
                        JOIN public.claims ca ON ca.id = cva.claim_id
                        JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
                        JOIN public.claims cb ON cb.id = cvb.claim_id
                        WHERE x.id = :xid AND x.org_id = :org_id
                        """
                    ),
                    {"xid": str(link.entity_id), "org_id": str(org_id)},
                )
                .mappings()
                .first()
            )
            if x_row:
                if x_row["status"] in ("open", "reviewing", "confirmed"):
                    has_drift = True
                rev_rows = (
                    db.execute(
                        text(
                            """
                            SELECT p.email AS reviewer_email, r.decision, r.notes, r.created_at
                            FROM public.contradiction_reviews r
                            LEFT JOIN public.profiles p ON p.id = r.reviewer_id
                            WHERE r.contradiction_id = :xid AND r.org_id = :org_id
                            ORDER BY r.created_at DESC
                            """
                        ),
                        {"xid": str(link.entity_id), "org_id": str(org_id)},
                    )
                    .mappings()
                    .all()
                )
                contradictions.append(
                    LineageContradictionItem(
                        **x_row,
                        relation=link.relation,
                        reviews=[LineageReviewItem(**rv) for rv in rev_rows],
                    )
                )

    tl_rows = (
        db.execute(
            text(
                """
                SELECT a.action, p.email AS actor_email, a.metadata, a.created_at
                FROM public.audit_logs a
                LEFT JOIN public.profiles p ON p.id = a.actor_id
                WHERE a.org_id = :org_id AND a.entity_type = 'decision' AND a.entity_id = :did
                ORDER BY a.created_at DESC
                """
            ),
            {"org_id": str(org_id), "did": str(decision_id)},
        )
        .mappings()
        .all()
    )
    timeline = [DecisionTimelineEvent(**t) for t in tl_rows]

    return DecisionLineageResponse(
        decision=dec,
        supporting_claims=supporting_claims,
        opposing_claims=opposing_claims,
        documents=documents,
        contradictions=contradictions,
        has_outdated_or_disputed_evidence=has_drift,
        timeline=timeline,
    )
