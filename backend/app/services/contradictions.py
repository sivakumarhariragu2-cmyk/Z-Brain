import json
import re
from decimal import Decimal, InvalidOperation
from typing import Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, get_llm_provider
from app.core.security import AuthenticatedUser
from app.schemas.claims import EvidenceSpanResponse
from app.schemas.contradictions import (
    ContradictionClaimSide,
    ContradictionDetailResponse,
    ContradictionReviewRequest,
    ContradictionReviewResponse,
    ContradictionScanResponse,
    ContradictionSeverity,
    ContradictionStatus,
    ContradictionSummary,
    ContradictionType,
    ReviewDecision,
)
from app.services.orgs import ensure_profile, get_organization

_TIME_UNIT_TO_DAYS = {
    "days": Decimal("1"),
    "weeks": Decimal("7"),
    "months": Decimal("30"),
    "years": Decimal("365"),
}

_PROCESS_OPPOSITES = (
    ({"required", "mandatory", "must"}, {"optional", "not_required", "prohibited", "forbidden", "exempt"}),
    ({"prohibited", "forbidden", "never", "disallowed"}, {"allowed", "permitted", "required", "mandatory"}),
    ({"automated", "automatic"}, {"manual", "manually"}),
)


def _norm(s: Optional[str]) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


def _parse_decimal(val: Optional[str]) -> Optional[Decimal]:
    if not val:
        return None
    try:
        return Decimal(val.replace(",", "").strip())
    except InvalidOperation:
        return None


def _compare_numeric_with_unit(
    val_a: Optional[str], unit_a: Optional[str], val_b: Optional[str], unit_b: Optional[str]
) -> Optional[Tuple[str, str]]:
    """Return (explanation, severity) if two numeric values conflict, else None."""
    num_a = _parse_decimal(val_a)
    num_b = _parse_decimal(val_b)
    if num_a is None or num_b is None:
        return None

    ua = _norm(unit_a)
    ub = _norm(unit_b)

    if ua == ub:
        if num_a != num_b:
            return (
                f"Numerical conflict: {val_a} {unit_a or ''} vs {val_b} {unit_b or ''} on the same subject and predicate.",
                "high",
            )
        return None

    if ua in _TIME_UNIT_TO_DAYS and ub in _TIME_UNIT_TO_DAYS:
        days_a = num_a * _TIME_UNIT_TO_DAYS[ua]
        days_b = num_b * _TIME_UNIT_TO_DAYS[ub]
        if days_a != days_b:
            return (
                f"Numerical duration conflict: {val_a} {unit_a} ({days_a} days) vs {val_b} {unit_b} ({days_b} days).",
                "high",
            )
    return None


def _evaluate_deterministic_pair(a: dict, b: dict) -> Optional[Tuple[ContradictionType, str, str, float]]:
    """
    Precision-first deterministic contradiction check.
    Returns (contradiction_type, severity, description, confidence) or None.
    """
    scope_a = _norm(a.get("condition_scope"))
    scope_b = _norm(b.get("condition_scope"))
    # Different explicit scopes are NOT contradictions (e.g., enterprise vs consumer)
    if scope_a and scope_b and scope_a != scope_b:
        return None
    if bool(scope_a) != bool(scope_b):
        # One is scoped to a specific condition/department while the other is unscoped
        return None

    subj_a = _norm(a.get("subject"))
    subj_b = _norm(b.get("subject"))
    pred_a = _norm(a.get("predicate"))
    pred_b = _norm(b.get("predicate"))

    if not (subj_a and subj_b and pred_a and pred_b):
        return None
    if subj_a != subj_b or pred_a != pred_b:
        return None

    eff_a = a.get("effective_date")
    eff_b = b.get("effective_date")

    # 1. Temporal contradiction: same subject/predicate with conflicting effective_date
    # when both values match or one is an effective-date/deadline predicate
    if eff_a and eff_b and eff_a != eff_b:
        if "effective" in pred_a or "deadline" in pred_a or "date" in pred_a or _norm(a.get("value")) == _norm(b.get("value")):
            return (
                ContradictionType.temporal,
                "high",
                f"Temporal conflict on '{a['subject']}' ({a['predicate']}): effective date {eff_a} vs {eff_b}.",
                0.90,
            )
        # Distinct effective periods for different policy versions are historical evolution, not a contradiction
        return None

    # 2. Numerical contradiction
    num_cmp = _compare_numeric_with_unit(a.get("value"), a.get("unit"), b.get("value"), b.get("unit"))
    if num_cmp is not None:
        desc, sev = num_cmp
        return ContradictionType.numerical, sev, desc, 0.95

    val_a = _norm(a.get("value"))
    val_b = _norm(b.get("value"))
    if not val_a or not val_b or val_a == val_b:
        return None

    # 3. Authority contradiction
    if any(k in pred_a for k in ("approv", "owner", "authority", "sign_off", "escalat", "reviewer")):
        return (
            ContradictionType.authority,
            "high",
            f"Authority conflict on '{a['subject']}' ({a['predicate']}): '{a['value']}' vs '{b['value']}'.",
            0.88,
        )

    # 4. Process contradiction (opposing requirement/modality values or distinct workflow steps)
    tokens_a = set(re.split(r"[\s_/-]+", val_a))
    tokens_b = set(re.split(r"[\s_/-]+", val_b))
    for left_set, right_set in _PROCESS_OPPOSITES:
        if (tokens_a & left_set and tokens_b & right_set) or (tokens_b & left_set and tokens_a & right_set):
            return (
                ContradictionType.process,
                "high",
                f"Process conflict on '{a['subject']}' ({a['predicate']}): '{a['value']}' vs '{b['value']}'.",
                0.90,
            )

    if any(k in pred_a for k in ("process", "workflow", "procedure", "method", "requirement", "step")):
        return (
            ContradictionType.process,
            "medium",
            f"Process conflict on '{a['subject']}' ({a['predicate']}): '{a['value']}' vs '{b['value']}'.",
            0.82,
        )

    return None


def _evaluate_ai_pair(a: dict, b: dict) -> Optional[Tuple[ContradictionType, str, str, float, Optional[float]]]:
    """Optional AI/NLI verification for semantically close pairs without deterministic match."""
    try:
        llm = get_llm_provider()
    except AIProviderError:
        return None

    prompt = (
        f"Claim A ({a['claim_key']}): {a['statement']}\n"
        f"  Scope: {a.get('condition_scope') or 'general'}, Effective: {a.get('effective_date') or 'unspecified'}\n"
        f"Claim B ({b['claim_key']}): {b['statement']}\n"
        f"  Scope: {b.get('condition_scope') or 'general'}, Effective: {b.get('effective_date') or 'unspecified'}\n"
    )
    system = (
        "You are a precision-first contradiction judge. Return ONLY JSON: "
        '{"is_contradiction": bool, "contradiction_type": "numerical"|"temporal"|"authority"|"process", '
        '"severity": "low"|"medium"|"high"|"critical", "confidence": 0.0-1.0, '
        '"p_contradiction": 0.0-1.0, "p_entailment": 0.0-1.0, "explanation": "..."}. '
        "Different scopes or different effective periods are NOT contradictions."
    )
    try:
        out = llm.generate_json(system, prompt)
    except AIProviderError:
        return None

    if not out.get("is_contradiction"):
        return None
    conf = float(out.get("confidence", 0.0))
    if conf < 0.75:
        return None

    ctype_raw = str(out.get("contradiction_type", "process")).lower()
    ctype = (
        ContradictionType(ctype_raw)
        if ctype_raw in ContradictionType._value2member_map_
        else ContradictionType.process
    )
    sev_raw = str(out.get("severity", "medium")).lower()
    sev = sev_raw if sev_raw in ContradictionSeverity._value2member_map_ else "medium"
    p_c = float(out.get("p_contradiction", conf))
    p_e = float(out.get("p_entailment", 0.0))
    nli_score = max(-1.0, min(1.0, p_c - p_e))
    desc = str(out.get("explanation") or "AI-verified contradiction.").strip()
    return ctype, sev, desc, round(conf, 3), round(nli_score, 6)


def list_contradictions(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    c_status: Optional[str] = None,
    severity: Optional[str] = None,
    contradiction_type: Optional[str] = None,
) -> List[ContradictionSummary]:
    get_organization(db, user, org_id)
    query = """
        SELECT x.id, x.org_id, x.claim_version_a_id, x.claim_version_b_id,
               ca.claim_key AS claim_a_key, cva.statement AS claim_a_statement,
               cb.claim_key AS claim_b_key, cvb.statement AS claim_b_statement,
               x.contradiction_type, x.severity, x.status, x.detection_method,
               x.confidence, x.nli_score, x.description, x.detected_at
        FROM public.contradictions x
        JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
        JOIN public.claims ca ON ca.id = cva.claim_id
        JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
        JOIN public.claims cb ON cb.id = cvb.claim_id
        WHERE x.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if c_status:
        query += " AND x.status = CAST(:status AS public.contradiction_status)"
        params["status"] = c_status
    if severity:
        query += " AND x.severity = CAST(:severity AS public.contradiction_severity)"
        params["severity"] = severity
    if contradiction_type:
        query += " AND x.contradiction_type = CAST(:ctype AS public.contradiction_type)"
        params["ctype"] = contradiction_type

    query += " ORDER BY x.detected_at DESC"
    rows = db.execute(text(query), params).mappings().all()
    return [ContradictionSummary(**r) for r in rows]


def _load_claim_side(db: Session, org_id: UUID, cv_id: UUID) -> ContradictionClaimSide:
    row = (
        db.execute(
            text(
                """
                SELECT c.id AS claim_id, c.claim_key, c.lifecycle_status,
                       cv.id AS claim_version_id, cv.version_number, cv.statement,
                       cv.subject, cv.predicate, cv.value, cv.unit,
                       cv.condition_scope, cv.effective_date::text AS effective_date,
                       cv.confidence
                FROM public.claim_versions cv
                JOIN public.claims c ON c.id = cv.claim_id
                WHERE cv.id = :cv_id AND cv.org_id = :org_id
                """
            ),
            {"cv_id": str(cv_id), "org_id": str(org_id)},
        )
        .mappings()
        .one()
    )
    ev_rows = (
        db.execute(
            text(
                """
                SELECT es.id, es.claim_version_id, es.document_version_id,
                       dv.document_id, d.title AS document_title,
                       es.chunk_id, es.char_start, es.char_end, es.excerpt,
                       es.excerpt_sha256, es.locator, es.integrity_ok
                FROM public.evidence_spans es
                JOIN public.document_versions dv ON dv.id = es.document_version_id
                JOIN public.documents d ON d.id = dv.document_id
                WHERE es.claim_version_id = :cv_id AND es.org_id = :org_id
                """
            ),
            {"cv_id": str(cv_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return ContradictionClaimSide(**row, evidence_spans=[EvidenceSpanResponse(**e) for e in ev_rows])


def get_contradiction_detail(
    db: Session, user: AuthenticatedUser, org_id: UUID, contradiction_id: UUID
) -> ContradictionDetailResponse:
    get_organization(db, user, org_id)
    row = (
        db.execute(
            text(
                """
                SELECT x.id, x.org_id, x.claim_version_a_id, x.claim_version_b_id,
                       ca.claim_key AS claim_a_key, cva.statement AS claim_a_statement,
                       cb.claim_key AS claim_b_key, cvb.statement AS claim_b_statement,
                       x.contradiction_type, x.severity, x.status, x.detection_method,
                       x.confidence, x.nli_score, x.description, x.detected_at
                FROM public.contradictions x
                JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
                JOIN public.claims ca ON ca.id = cva.claim_id
                JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
                JOIN public.claims cb ON cb.id = cvb.claim_id
                WHERE x.id = :id AND x.org_id = :org_id
                """
            ),
            {"id": str(contradiction_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contradiction not found.")

    side_a = _load_claim_side(db, org_id, row["claim_version_a_id"])
    side_b = _load_claim_side(db, org_id, row["claim_version_b_id"])

    rev_rows = (
        db.execute(
            text(
                """
                SELECT r.id, r.contradiction_id, r.reviewer_id, p.email AS reviewer_email,
                       r.decision, r.notes, r.created_at
                FROM public.contradiction_reviews r
                LEFT JOIN public.profiles p ON p.id = r.reviewer_id
                WHERE r.contradiction_id = :id AND r.org_id = :org_id
                ORDER BY r.created_at DESC
                """
            ),
            {"id": str(contradiction_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return ContradictionDetailResponse(
        **row,
        claim_a=side_a,
        claim_b=side_b,
        reviews=[ContradictionReviewResponse(**r) for r in rev_rows],
    )


def scan_contradictions(
    db: Session, user: AuthenticatedUser, org_id: UUID
) -> ContradictionScanResponse:
    get_organization(db, user, org_id)
    allowed = db.execute(
        text("SELECT public.has_org_role(:org_id, 'reviewer', 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewers cannot trigger contradiction scans.",
        )
    ensure_profile(db, user)

    claims = (
        db.execute(
            text(
                """
                SELECT c.id AS claim_id, c.claim_key, c.lifecycle_status,
                       cv.id AS cv_id, cv.statement, cv.subject, cv.predicate,
                       cv.value, cv.unit, cv.condition_scope, cv.effective_date
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.org_id = :org_id
                  AND c.lifecycle_status NOT IN ('retired', 'superseded', 'expired')
                ORDER BY c.created_at ASC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    newly_created_ids: List[UUID] = []

    for i in range(len(claims)):
        for j in range(i + 1, len(claims)):
            a = dict(claims[i])
            b = dict(claims[j])

            det = _evaluate_deterministic_pair(a, b)
            method = "rule"
            nli_score: Optional[float] = None

            if det is not None:
                ctype, sev, desc, conf = det
            else:
                # Check pgvector similarity if embeddings exist for both claim versions
                sim = db.execute(
                    text(
                        """
                        SELECT 1 - (e1.embedding <=> e2.embedding) AS cosine_sim
                        FROM public.embeddings e1
                        JOIN public.embeddings e2 ON e2.org_id = e1.org_id
                        WHERE e1.org_id = :org_id
                          AND e1.owner_type = 'claim_version' AND e1.owner_id = :a_id
                          AND e2.owner_type = 'claim_version' AND e2.owner_id = :b_id
                        LIMIT 1
                        """
                    ),
                    {"org_id": str(org_id), "a_id": str(a["cv_id"]), "b_id": str(b["cv_id"])},
                ).scalar()
                if sim is None or sim < 0.78:
                    continue
                # Scope/date exclusion before AI check
                if _norm(a.get("condition_scope")) != _norm(b.get("condition_scope")):
                    continue
                ai_res = _evaluate_ai_pair(a, b)
                if ai_res is None:
                    continue
                ctype, sev, desc, conf, nli_score = ai_res
                method = "llm"

            new_id = uuid4()
            inserted_id = db.execute(
                text(
                    """
                    INSERT INTO public.contradictions (
                        id, org_id, claim_version_a_id, claim_version_b_id,
                        description, severity, status, detection_method,
                        contradiction_type, confidence, nli_score, created_by
                    )
                    VALUES (
                        :id, :org_id, :a_id, :b_id,
                        :desc, CAST(:sev AS public.contradiction_severity), 'open', :method,
                        CAST(:ctype AS public.contradiction_type), :conf, :nli, :created_by
                    )
                    ON CONFLICT (org_id, LEAST(claim_version_a_id, claim_version_b_id), GREATEST(claim_version_a_id, claim_version_b_id))
                    DO NOTHING
                    RETURNING id
                    """
                ),
                {
                    "id": str(new_id),
                    "org_id": str(org_id),
                    "a_id": str(a["cv_id"]),
                    "b_id": str(b["cv_id"]),
                    "desc": desc,
                    "sev": sev,
                    "method": method,
                    "ctype": ctype.value,
                    "conf": round(conf, 3),
                    "nli": nli_score,
                    "created_by": str(user.id),
                },
            ).scalar()
            if inserted_id:
                newly_created_ids.append(inserted_id)

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, metadata) "
            "VALUES (:org_id, :actor_id, 'contradiction_scan_completed', 'contradiction', CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "meta": json.dumps({"scanned_claims": len(claims), "newly_detected": len(newly_created_ids)}),
        },
    )

    findings = list_contradictions(db, user, org_id)
    return ContradictionScanResponse(
        scanned_claims=len(claims),
        newly_detected=len(newly_created_ids),
        findings=findings,
    )


def review_contradiction(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    contradiction_id: UUID,
    payload: ContradictionReviewRequest,
) -> ContradictionDetailResponse:
    get_organization(db, user, org_id)
    can_review = db.execute(
        text("SELECT public.has_org_role(:org_id, 'reviewer', 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not can_review:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewers cannot submit contradiction reviews.",
        )
    ensure_profile(db, user)
    detail = get_contradiction_detail(db, user, org_id, contradiction_id)

    db.execute(
        text(
            """
            INSERT INTO public.contradiction_reviews (org_id, contradiction_id, reviewer_id, decision, notes)
            VALUES (:org_id, :cid, :rid, CAST(:decision AS public.review_decision), :notes)
            """
        ),
        {
            "org_id": str(org_id),
            "cid": str(contradiction_id),
            "rid": str(user.id),
            "decision": payload.decision.value,
            "notes": payload.notes.strip() if payload.notes else None,
        },
    )

    can_update_status = db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()

    if can_update_status:
        if payload.resolve:
            new_status = ContradictionStatus.resolved.value
        elif payload.decision == ReviewDecision.confirm:
            new_status = ContradictionStatus.confirmed.value
        elif payload.decision == ReviewDecision.dismiss:
            new_status = ContradictionStatus.dismissed.value
        else:
            new_status = ContradictionStatus.reviewing.value

        db.execute(
            text(
                "UPDATE public.contradictions SET status = CAST(:s AS public.contradiction_status) "
                "WHERE id = :id AND org_id = :org_id"
            ),
            {"s": new_status, "id": str(contradiction_id), "org_id": str(org_id)},
        )

        # On confirm, mark active/verified claims as disputed (never picking one side as winner)
        if payload.decision == ReviewDecision.confirm and not payload.resolve:
            for side in (detail.claim_a, detail.claim_b):
                if side.lifecycle_status.value in ("active", "verified", "under_review"):
                    with db.begin_nested():
                        db.execute(
                            text(
                                "UPDATE public.claims SET lifecycle_status = 'disputed' "
                                "WHERE id = :cid AND org_id = :org_id"
                            ),
                            {"cid": str(side.claim_id), "org_id": str(org_id)},
                        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'contradiction_reviewed', 'contradiction', :cid, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "cid": str(contradiction_id),
            "meta": json.dumps({"decision": payload.decision.value, "resolve": payload.resolve}),
        },
    )

    return get_contradiction_detail(db, user, org_id, contradiction_id)
