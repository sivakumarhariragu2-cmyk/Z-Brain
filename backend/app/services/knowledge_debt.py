import json
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.knowledge_debt import (
    DebtAssignRequest,
    DebtAuditEntry,
    DebtCategory,
    DebtCategoryBreakdown,
    DebtDistributionItem,
    DebtRecalculateRequest,
    DebtRemediationRequest,
    DebtSeverity,
    DebtSnapshotResponse,
    DebtStatus,
    KnowledgeDebtItemResponse,
    KnowledgeDebtListResponse,
    KnowledgeDebtSummaryResponse,
)
from app.services.orgs import ensure_profile, get_organization

SEVERITY_WEIGHTS: Dict[DebtSeverity, int] = {
    DebtSeverity.critical: 10,
    DebtSeverity.high: 6,
    DebtSeverity.medium: 3,
    DebtSeverity.low: 1,
}

CATEGORY_META: Dict[DebtCategory, Tuple[str, str]] = {
    DebtCategory.stale_knowledge: (
        "Stale Knowledge",
        "Claims superseded/expired, past effective/review dates, or tied to non-current document versions.",
    ),
    DebtCategory.unverified_knowledge: (
        "Unverified Knowledge",
        "Claims lacking valid evidence spans or with broken/out-of-bounds source references.",
    ),
    DebtCategory.contradictory_knowledge: (
        "Contradictory Knowledge",
        "Open or in-review contradictions affecting active company knowledge.",
    ),
    DebtCategory.low_confidence: (
        "Low-Confidence Knowledge",
        "Non-retired claims with confidence < 0.65 or repeated negative/false-positive feedback.",
    ),
    DebtCategory.ownership_review: (
        "Ownership & Review Debt",
        "Claims missing an owner or awaiting review/approval, and decisions without evidence links.",
    ),
    DebtCategory.documentation_gap: (
        "Documentation Gaps",
        "Open knowledge gaps, completed documents with zero claims, or subjects lacking verified claims.",
    ),
}

CATEGORY_TO_DB_TYPE: Dict[DebtCategory, str] = {
    DebtCategory.stale_knowledge: "stale_claim",
    DebtCategory.unverified_knowledge: "missing_evidence",
    DebtCategory.contradictory_knowledge: "unresolved_contradiction",
    DebtCategory.low_confidence: "missing_evidence",
    DebtCategory.ownership_review: "undocumented_decision",
    DebtCategory.documentation_gap: "coverage_gap",
}

SEVERITY_THRESHOLDS: Dict[str, str] = {
    "Healthy (Low)": "0.0 – 19.99",
    "Moderate (Medium)": "20.0 – 44.99",
    "Elevated (High)": "45.0 – 69.99",
    "Critical": "70.0 – 100.0",
}


@dataclass
class _Candidate:
    fingerprint: str
    category: DebtCategory
    debt_type: str
    severity: DebtSeverity
    title: str
    reason: str
    recommended_action: str
    claim_id: Optional[UUID] = None
    contradiction_id: Optional[UUID] = None
    document_id: Optional[UUID] = None
    gap_id: Optional[UUID] = None
    subject: Optional[str] = None
    document_title: Optional[str] = None


def _require_editor_plus(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Editor, admin, or owner role is required to manage Knowledge Debt remediation.",
        )


def _health_band(score: float, has_records: bool) -> str:
    if not has_records:
        return "No Data"
    if score < 20.0:
        return "Healthy"
    if score < 45.0:
        return "Moderate"
    if score < 70.0:
        return "Elevated"
    return "Critical"


def _detect_candidates(db: Session, org_id: UUID) -> Tuple[List[_Candidate], Dict[str, int]]:
    """Deterministically detect unique Knowledge Debt candidates from actual org records."""
    candidates: List[_Candidate] = []
    seen_fps: set[str] = set()

    def add_candidate(c: _Candidate) -> None:
        if c.fingerprint not in seen_fps:
            seen_fps.add(c.fingerprint)
            candidates.append(c)

    # Counts for org context
    counts_row = (
        db.execute(
            text(
                """
                SELECT
                    (SELECT COUNT(*) FROM public.claims WHERE org_id = :org_id) AS total_claims,
                    (SELECT COUNT(*) FROM public.claims WHERE org_id = :org_id AND lifecycle_status IN ('verified', 'active')) AS verified_claims,
                    (SELECT COUNT(*) FROM public.documents WHERE org_id = :org_id) AS total_docs,
                    (SELECT COUNT(*) FROM public.decisions WHERE org_id = :org_id) AS total_decisions,
                    (SELECT COUNT(*) FROM public.knowledge_gaps WHERE org_id = :org_id) AS total_gaps,
                    (SELECT COUNT(*) FROM public.contradictions WHERE org_id = :org_id) AS total_contradictions
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .one()
    )
    counts = {k: int(v or 0) for k, v in counts_row.items()}

    # 1. Claims scan (Stale, Unverified, Low-Confidence, Ownership/Review)
    claim_rows = (
        db.execute(
            text(
                """
                SELECT
                    c.id AS claim_id,
                    c.claim_key,
                    c.lifecycle_status::text AS lifecycle_status,
                    cv.owner_id,
                    c.updated_at,
                    cv.id AS claim_version_id,
                    cv.subject,
                    cv.confidence,
                    cv.valid_until,
                    src.document_id,
                    src.doc_is_current,
                    src.document_title,
                    (SELECT COUNT(*) FROM public.evidence_spans es WHERE es.claim_version_id = cv.id) AS span_count,
                    (
                        SELECT COUNT(*)
                        FROM public.evidence_spans es
                        LEFT JOIN public.document_versions edv ON edv.id = es.document_version_id
                        WHERE es.claim_version_id = cv.id
                          AND (
                              edv.id IS NULL
                              OR es.char_start < 0
                              OR es.char_end <= es.char_start
                              OR es.char_end > COALESCE(length(edv.extracted_text), 0)
                          )
                    ) AS broken_span_count,
                    (
                        SELECT COUNT(*)
                        FROM public.feedback_events fe
                        WHERE fe.org_id = :org_id
                          AND fe.target_type = 'claim'
                          AND fe.target_id = c.id
                          AND fe.is_helpful IS FALSE
                    ) AS neg_feedback_count
                FROM public.claims c
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                LEFT JOIN LATERAL (
                    SELECT dv.document_id, (d.current_version_id = dv.id) AS doc_is_current, d.title AS document_title
                    FROM public.evidence_spans es
                    JOIN public.document_versions dv ON dv.id = es.document_version_id
                    JOIN public.documents d ON d.id = dv.document_id
                    WHERE es.claim_version_id = cv.id
                    ORDER BY dv.version_number DESC
                    LIMIT 1
                ) src ON true
                WHERE c.org_id = :org_id
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    stale_claims_count = 0
    for r in claim_rows:
        cid = r["claim_id"]
        ckey = r["claim_key"]
        lstatus = r["lifecycle_status"]
        doc_id = r["document_id"]
        doc_title = r["document_title"]
        subject = r["subject"]
        is_retired = lstatus in ("superseded", "expired")

        # A. Stale Knowledge
        stale_reasons: List[str] = []
        if lstatus == "expired":
            stale_reasons.append("lifecycle status is 'expired'")
        elif lstatus == "superseded":
            stale_reasons.append("claim has been superseded")
        if r["doc_is_current"] is False:
            stale_reasons.append("source document has a newer version")
        if r["valid_until"] is not None:
            past_eff = db.execute(
                text("SELECT (:dt)::timestamptz < now()"),
                {"dt": r["valid_until"]},
            ).scalar()
            if past_eff:
                stale_reasons.append("valid_until date has passed")
        if r["updated_at"] is not None:
            past_rev = db.execute(
                text("SELECT (:dt)::timestamptz < now() - interval '180 days'"),
                {"dt": r["updated_at"]},
            ).scalar()
            if past_rev:
                stale_reasons.append("not reviewed in over 180 days")

        if stale_reasons:
            stale_claims_count += 1
            sev = DebtSeverity.high if (lstatus == "expired" or r["doc_is_current"] is False) else DebtSeverity.medium
            add_candidate(
                _Candidate(
                    fingerprint=f"stale:claim:{cid}",
                    category=DebtCategory.stale_knowledge,
                    debt_type="expired_policy" if lstatus == "expired" else "stale_claim",
                    severity=sev,
                    title=f"Stale knowledge on {ckey}",
                    reason=f"Claim {ckey} is stale because " + "; ".join(stale_reasons) + ".",
                    recommended_action="Reverify claim against the latest document version or retire/update its effective dates.",
                    claim_id=cid,
                    document_id=doc_id,
                    subject=subject,
                    document_title=doc_title,
                )
            )

        if not is_retired:
            # B. Unverified Knowledge (missing or broken evidence spans)
            span_count = int(r["span_count"] or 0)
            broken_count = int(r["broken_span_count"] or 0)
            if span_count == 0 or broken_count > 0:
                reason = (
                    f"Claim {ckey} has {broken_count} broken or out-of-bounds evidence span(s)."
                    if broken_count > 0
                    else f"Claim {ckey} has no supporting evidence spans."
                )
                add_candidate(
                    _Candidate(
                        fingerprint=f"unverified:claim:{cid}",
                        category=DebtCategory.unverified_knowledge,
                        debt_type="missing_evidence",
                        severity=DebtSeverity.high if broken_count > 0 else DebtSeverity.medium,
                        title=f"Unverified evidence for {ckey}",
                        reason=reason,
                        recommended_action="Attach a valid evidence span from a current document version or run Evidence Integrity reverification.",
                        claim_id=cid,
                        document_id=doc_id,
                        subject=subject,
                        document_title=doc_title,
                    )
                )

            # D. Low-Confidence Knowledge
            conf = float(r["confidence"]) if r["confidence"] is not None else 0.0
            neg_fb = int(r["neg_feedback_count"] or 0)
            if conf < 0.65 or neg_fb >= 2:
                reasons_lc = []
                if conf < 0.65:
                    reasons_lc.append(f"confidence score is {conf:.2f} (< 0.65)")
                if neg_fb >= 2:
                    reasons_lc.append(f"received {neg_fb} negative feedback submissions")
                add_candidate(
                    _Candidate(
                        fingerprint=f"low_conf:claim:{cid}",
                        category=DebtCategory.low_confidence,
                        debt_type="missing_evidence",
                        severity=DebtSeverity.high if neg_fb >= 2 else DebtSeverity.medium,
                        title=f"Low-confidence knowledge: {ckey}",
                        reason=f"Claim {ckey} " + " and ".join(reasons_lc) + ".",
                        recommended_action="Review extracted claim text, corroborate with additional sources, or submit a human correction.",
                        claim_id=cid,
                        document_id=doc_id,
                        subject=subject,
                        document_title=doc_title,
                    )
                )

            # E. Ownership and Review Debt (claims)
            own_reasons = []
            if r["owner_id"] is None:
                own_reasons.append("has no assigned owner")
            if lstatus in ("proposed", "under_review"):
                own_reasons.append(f"is awaiting review/approval (status '{lstatus}')")
            if own_reasons:
                add_candidate(
                    _Candidate(
                        fingerprint=f"ownership:claim:{cid}",
                        category=DebtCategory.ownership_review,
                        debt_type="undocumented_decision",
                        severity=DebtSeverity.medium if lstatus == "proposed" else DebtSeverity.low,
                        title=f"Ownership/review pending for {ckey}",
                        reason=f"Claim {ckey} " + " and ".join(own_reasons) + ".",
                        recommended_action="Assign an owner and complete lifecycle verification/activation in Claim Ledger.",
                        claim_id=cid,
                        document_id=doc_id,
                        subject=subject,
                        document_title=doc_title,
                    )
                )

    counts["stale_claims_count"] = stale_claims_count

    # 2. C. Contradictory Knowledge (open or in_review contradictions)
    contra_rows = (
        db.execute(
            text(
                """
                SELECT x.id, x.contradiction_type::text AS ctype, x.severity::text AS severity,
                       x.status::text AS status, x.description, cva.claim_id AS claim_a_id,
                       ca.claim_key AS key_a, cb.claim_key AS key_b
                FROM public.contradictions x
                LEFT JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
                LEFT JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
                LEFT JOIN public.claims ca ON ca.id = cva.claim_id
                LEFT JOIN public.claims cb ON cb.id = cvb.claim_id
                WHERE x.org_id = :org_id
                  AND x.status IN ('open', 'reviewing', 'confirmed')
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    for r in contra_rows:
        sev = DebtSeverity(r["severity"]) if r["severity"] in DebtSeverity._value2member_map_ else DebtSeverity.high
        add_candidate(
            _Candidate(
                fingerprint=f"contradiction:{r['id']}",
                category=DebtCategory.contradictory_knowledge,
                debt_type="unresolved_contradiction",
                severity=sev,
                title=f"Unresolved {r['ctype']} contradiction ({r['key_a'] or 'Claim A'} vs {r['key_b'] or 'Claim B'})",
                reason=r["description"] or "Active contradiction remains unresolved in Contradiction Court.",
                recommended_action="Inspect both claims in Contradiction Court and resolve or supersede the conflicting claim.",
                claim_id=r["claim_a_id"],
                contradiction_id=r["id"],
            )
        )

    # 3. E. Ownership & Review Debt (Decisions without evidence links)
    dec_rows = (
        db.execute(
            text(
                """
                SELECT d.id, d.title
                FROM public.decisions d
                WHERE d.org_id = :org_id
                  AND NOT EXISTS (
                      SELECT 1 FROM public.decision_links dl WHERE dl.decision_id = d.id AND dl.org_id = :org_id
                  )
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    for r in dec_rows:
        add_candidate(
            _Candidate(
                fingerprint=f"ownership:decision:{r['id']}",
                category=DebtCategory.ownership_review,
                debt_type="undocumented_decision",
                severity=DebtSeverity.medium,
                title=f"Decision lacks supporting links: {r['title']}",
                reason=f"Decision '{r['title']}' has no linked supporting claims or documents in Decision Lineage.",
                recommended_action="Link supporting claims or source documents to this decision in Decision Lineage.",
            )
        )

    # 4. F. Documentation Gaps (open knowledge_gaps + parsed documents with 0 claims)
    gap_rows = (
        db.execute(
            text(
                """
                SELECT id, title, description
                FROM public.knowledge_gaps
                WHERE org_id = :org_id AND status IN ('open', 'in_progress', 'blocked')
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    for r in gap_rows:
        add_candidate(
            _Candidate(
                fingerprint=f"gap:{r['id']}",
                category=DebtCategory.documentation_gap,
                debt_type="coverage_gap",
                severity=DebtSeverity.medium,
                title=f"Knowledge gap: {r['title']}",
                reason=r["description"] or f"Open knowledge gap '{r['title']}' has not been resolved.",
                recommended_action="Run a Gap Interview or upload authoritative documentation covering this topic.",
                gap_id=r["id"],
            )
        )

    doc_gap_rows = (
        db.execute(
            text(
                """
                SELECT d.id, d.title
                FROM public.documents d
                WHERE d.org_id = :org_id
                  AND d.status = 'ready'
                  AND NOT EXISTS (
                      SELECT 1
                      FROM public.document_versions dv
                      JOIN public.evidence_spans es ON es.document_version_id = dv.id
                      WHERE dv.document_id = d.id AND dv.org_id = :org_id
                  )
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    for r in doc_gap_rows:
        add_candidate(
            _Candidate(
                fingerprint=f"doc_gap:{r['id']}",
                category=DebtCategory.documentation_gap,
                debt_type="coverage_gap",
                severity=DebtSeverity.low,
                title=f"Document has no extracted claims: {r['title']}",
                reason=f"Document '{r['title']}' is ingested but has zero structured claims in the Claim Ledger.",
                recommended_action="Extract claims from this document in Claim Ledger or verify whether it is informational only.",
                document_id=r["id"],
                document_title=r["title"],
            )
        )

    return candidates, counts


def _parse_details(raw: Optional[str], debt_type: str) -> Dict[str, Any]:
    if raw:
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError:
            pass
    default_cat = DebtCategory.stale_knowledge
    if debt_type == "missing_evidence":
        default_cat = DebtCategory.unverified_knowledge
    elif debt_type == "unresolved_contradiction":
        default_cat = DebtCategory.contradictory_knowledge
    elif debt_type == "undocumented_decision":
        default_cat = DebtCategory.ownership_review
    elif debt_type == "coverage_gap":
        default_cat = DebtCategory.documentation_gap
    return {
        "category": default_cat.value,
        "reason": raw or "Detected knowledge debt item.",
        "recommended_action": "Review and resolve the underlying knowledge issue.",
    }


def _derive_debt_audit(db: Session, org_id: UUID, debt_id: UUID) -> Tuple[Optional[UUID], Optional[str], List[DebtAuditEntry]]:
    rows = (
        db.execute(
            text(
                """
                SELECT a.action, p.email AS actor_email, a.metadata, a.created_at
                FROM public.audit_logs a
                LEFT JOIN public.profiles p ON p.id = a.actor_id
                WHERE a.org_id = :org_id
                  AND a.entity_id = :did
                  AND a.action LIKE 'debt_%'
                ORDER BY a.created_at ASC
                """
            ),
            {"org_id": str(org_id), "did": str(debt_id)},
        )
        .mappings()
        .all()
    )
    assigned_to: Optional[UUID] = None
    assigned_email: Optional[str] = None
    history: List[DebtAuditEntry] = []
    for r in rows:
        meta = r["metadata"] or {}
        if meta.get("assigned_to"):
            assigned_to = UUID(str(meta["assigned_to"]))
            assigned_email = meta.get("assigned_to_email")
        history.append(DebtAuditEntry(**r))
    history.reverse()
    return assigned_to, assigned_email, history


def _fetch_debt_items(db: Session, org_id: UUID) -> List[KnowledgeDebtItemResponse]:
    rows = (
        db.execute(
            text(
                """
                SELECT
                    k.id, k.org_id, k.debt_type::text AS debt_type, k.title, k.details,
                    k.severity::text AS severity, k.status::text AS status,
                    k.claim_id, k.contradiction_id, k.document_id, k.gap_id,
                    k.detected_at, k.resolved_at,
                    c.claim_key, cv.subject,
                    COALESCE(d_direct.title, src.document_title) AS document_title,
                    COALESCE(k.document_id, src.document_id) AS resolved_document_id,
                    src.document_version_number,
                    (SELECT es.excerpt FROM public.evidence_spans es WHERE es.claim_version_id = cv.id LIMIT 1) AS evidence_excerpt
                FROM public.knowledge_debt_items k
                LEFT JOIN public.claims c ON c.id = k.claim_id
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                LEFT JOIN LATERAL (
                    SELECT d_claim.id AS document_id, d_claim.title AS document_title, dv.version_number AS document_version_number
                    FROM public.evidence_spans es
                    JOIN public.document_versions dv ON dv.id = es.document_version_id
                    JOIN public.documents d_claim ON d_claim.id = dv.document_id
                    WHERE es.claim_version_id = cv.id
                    ORDER BY dv.version_number DESC
                    LIMIT 1
                ) src ON true
                LEFT JOIN public.documents d_direct ON d_direct.id = k.document_id
                WHERE k.org_id = :org_id
                ORDER BY
                    CASE k.severity WHEN 'critical' THEN 1 WHEN 'high' THEN 2 WHEN 'medium' THEN 3 ELSE 4 END,
                    k.detected_at DESC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    items: List[KnowledgeDebtItemResponse] = []
    for r in rows:
        meta = _parse_details(r["details"], r["debt_type"])
        cat_str = meta.get("category", DebtCategory.stale_knowledge.value)
        cat = DebtCategory(cat_str) if cat_str in DebtCategory._value2member_map_ else DebtCategory.stale_knowledge
        sev = DebtSeverity(r["severity"])
        st_val = r["status"] if r["status"] in DebtStatus._value2member_map_ else DebtStatus.open.value
        assigned_to, assigned_email, history = _derive_debt_audit(db, org_id, r["id"])
        items.append(
            KnowledgeDebtItemResponse(
                id=r["id"],
                org_id=r["org_id"],
                category=cat,
                debt_type=r["debt_type"],
                title=r["title"],
                reason=meta.get("reason", r["title"]),
                recommended_action=meta.get("recommended_action", "Review and resolve underlying issue."),
                severity=sev,
                status=DebtStatus(st_val),
                severity_weight=SEVERITY_WEIGHTS[sev],
                claim_id=r["claim_id"],
                claim_key=r["claim_key"],
                subject=meta.get("subject") or r["subject"],
                document_id=r["resolved_document_id"],
                document_title=meta.get("document_title") or r["document_title"],
                document_version_number=r["document_version_number"],
                contradiction_id=r["contradiction_id"],
                gap_id=r["gap_id"],
                assigned_to=assigned_to,
                assigned_to_email=assigned_email,
                evidence_excerpt=r["evidence_excerpt"],
                detected_at=r["detected_at"],
                resolved_at=r["resolved_at"],
                history=history,
            )
        )
    return items


def _compute_score(open_items: List[Tuple[DebtCategory, DebtSeverity]], counts: Dict[str, int]) -> Tuple[float, int, bool]:
    has_records = (
        counts["total_claims"] + counts["total_docs"] + counts["total_decisions"] + counts["total_gaps"] + counts["total_contradictions"]
    ) > 0
    if not has_records:
        return 0.0, 0, False
    raw_points = sum(SEVERITY_WEIGHTS[sev] for _, sev in open_items)
    knowledge_units = max(counts["total_claims"] + counts["total_docs"] + counts["total_decisions"], 1)
    denominator = max(knowledge_units * 10.0, 20.0)
    score = min(100.0, round((raw_points / denominator) * 100.0, 2))
    return score, raw_points, True


def recalculate_debt(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: DebtRecalculateRequest
) -> KnowledgeDebtSummaryResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    candidates, counts = _detect_candidates(db, org_id)
    candidate_by_fp = {c.fingerprint: c for c in candidates}

    existing_rows = (
        db.execute(
            text("SELECT id, debt_type::text AS debt_type, details, status::text AS status FROM public.knowledge_debt_items WHERE org_id = :org_id"),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    existing_by_fp: Dict[str, dict] = {}
    for er in existing_rows:
        meta = _parse_details(er["details"], er["debt_type"])
        fp = meta.get("fingerprint")
        if fp:
            existing_by_fp[fp] = dict(er)

    # 1. Insert new or re-open resolved items that recurred
    for fp, cand in candidate_by_fp.items():
        details_json = json.dumps(
            {
                "fingerprint": fp,
                "category": cand.category.value,
                "reason": cand.reason,
                "recommended_action": cand.recommended_action,
                "subject": cand.subject,
                "document_title": cand.document_title,
            }
        )
        ex = existing_by_fp.get(fp)
        if not ex:
            db.execute(
                text(
                    """
                    INSERT INTO public.knowledge_debt_items (
                        id, org_id, debt_type, title, details, severity, status,
                        claim_id, contradiction_id, document_id, gap_id
                    )
                    VALUES (
                        :id, :org_id, CAST(:dt AS public.debt_type), :title, :details,
                        CAST(:sev AS public.contradiction_severity), 'open',
                        :cid, :xid, :did, :gid
                    )
                    """
                ),
                {
                    "id": str(uuid4()),
                    "org_id": str(org_id),
                    "dt": cand.debt_type,
                    "title": cand.title,
                    "details": details_json,
                    "sev": cand.severity.value,
                    "cid": str(cand.claim_id) if cand.claim_id else None,
                    "xid": str(cand.contradiction_id) if cand.contradiction_id else None,
                    "did": str(cand.document_id) if cand.document_id else None,
                    "gid": str(cand.gap_id) if cand.gap_id else None,
                },
            )
        else:
            new_status = "open" if ex["status"] == "resolved" else ex["status"]
            db.execute(
                text(
                    """
                    UPDATE public.knowledge_debt_items
                    SET title = :title,
                        details = :details,
                        severity = CAST(:sev AS public.contradiction_severity),
                        status = CAST(:st AS public.work_item_status),
                        resolved_at = CASE WHEN :st = 'open' THEN NULL ELSE resolved_at END
                    WHERE id = :id AND org_id = :org_id
                    """
                ),
                {
                    "id": str(ex["id"]),
                    "org_id": str(org_id),
                    "title": cand.title,
                    "details": details_json,
                    "sev": cand.severity.value,
                    "st": new_status,
                },
            )

    # 2. Auto-resolve open items whose underlying condition no longer exists
    for fp, ex in existing_by_fp.items():
        if fp not in candidate_by_fp and ex["status"] != "resolved":
            db.execute(
                text(
                    "UPDATE public.knowledge_debt_items SET status = 'resolved', resolved_at = now() WHERE id = :id AND org_id = :org_id"
                ),
                {"id": str(ex["id"]), "org_id": str(org_id)},
            )

    if payload.capture_snapshot:
        score, raw_points, _ = _compute_score([(c.category, c.severity) for c in candidates], counts)
        cat_counts = {cat.value: 0 for cat in DebtCategory}
        for c in candidates:
            cat_counts[c.category.value] += 1

        snap_id = uuid4()
        db.execute(
            text(
                """
                INSERT INTO public.knowledge_debt_snapshots (
                    id, org_id, overall_score, score_breakdown,
                    open_contradiction_count, stale_claim_count, missing_evidence_count,
                    coverage_gap_count, undocumented_decision_count, expired_policy_count,
                    notes, created_by
                )
                VALUES (
                    :id, :org_id, :score, CAST(:breakdown AS jsonb),
                    :open_c, :stale_c, :missing_e, :cov_g, :undoc_d, :exp_p,
                    :notes, :uid
                )
                """
            ),
            {
                "id": str(snap_id),
                "org_id": str(org_id),
                "score": score,
                "breakdown": json.dumps(
                    {
                        "raw_weighted_points": raw_points,
                        "category_counts": cat_counts,
                    }
                ),
                "open_c": cat_counts[DebtCategory.contradictory_knowledge.value],
                "stale_c": cat_counts[DebtCategory.stale_knowledge.value],
                "missing_e": cat_counts[DebtCategory.unverified_knowledge.value] + cat_counts[DebtCategory.low_confidence.value],
                "cov_g": cat_counts[DebtCategory.documentation_gap.value],
                "undoc_d": cat_counts[DebtCategory.ownership_review.value],
                "exp_p": sum(1 for c in candidates if c.debt_type == "expired_policy"),
                "notes": payload.notes,
                "uid": str(user.id),
            },
        )
        db.execute(
            text(
                "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
                "VALUES (:org_id, :actor_id, 'debt_recalculated', 'knowledge_debt_snapshot', :sid, CAST(:meta AS jsonb))"
            ),
            {
                "org_id": str(org_id),
                "actor_id": str(user.id),
                "sid": str(snap_id),
                "meta": json.dumps({"overall_score": score, "open_items": len(candidates)}),
            },
        )

    return get_debt_summary(db, user, org_id)


def get_debt_summary(db: Session, user: AuthenticatedUser, org_id: UUID) -> KnowledgeDebtSummaryResponse:
    get_organization(db, user, org_id)
    _, counts = _detect_candidates(db, org_id)
    stored_items = _fetch_debt_items(db, org_id)

    # If org has knowledge records but has never run recalculate yet, evaluate live candidates read-only
    use_live = len(stored_items) == 0 and (
        counts["total_claims"] + counts["total_docs"] + counts["total_decisions"] + counts["total_gaps"] + counts["total_contradictions"]
    ) > 0

    if use_live:
        candidates, _ = _detect_candidates(db, org_id)
        open_pairs = [(c.category, c.severity) for c in candidates]
        open_items_for_dist = [
            {
                "category": c.category,
                "severity": c.severity,
                "claim_id": c.claim_id,
                "document_title": c.document_title,
                "subject": c.subject,
            }
            for c in candidates
        ]
        resolved_by_cat = {cat: 0 for cat in DebtCategory}
        total_resolved = 0
    else:
        open_list = [i for i in stored_items if i.status != DebtStatus.resolved]
        resolved_list = [i for i in stored_items if i.status == DebtStatus.resolved]
        open_pairs = [(i.category, i.severity) for i in open_list]
        open_items_for_dist = [
            {
                "category": i.category,
                "severity": i.severity,
                "claim_id": i.claim_id,
                "document_title": i.document_title,
                "subject": i.subject,
            }
            for i in open_list
        ]
        resolved_by_cat = {cat: sum(1 for r in resolved_list if r.category == cat) for cat in DebtCategory}
        total_resolved = len(resolved_list)

    score, raw_points, has_records = _compute_score(open_pairs, counts)

    cat_breakdown: List[DebtCategoryBreakdown] = []
    for cat in DebtCategory:
        label, rule_summary = CATEGORY_META[cat]
        cat_open = [p for p in open_pairs if p[0] == cat]
        pts = sum(SEVERITY_WEIGHTS[sev] for _, sev in cat_open)
        share = round((pts / raw_points) * 100.0, 1) if raw_points > 0 else 0.0
        cat_breakdown.append(
            DebtCategoryBreakdown(
                category=cat,
                label=label,
                open_count=len(cat_open),
                resolved_count=resolved_by_cat[cat],
                weighted_points=pts,
                share_pct=share,
                rule_summary=rule_summary,
            )
        )

    doc_map: Dict[str, Tuple[int, int]] = {}
    subj_map: Dict[str, Tuple[int, int]] = {}
    affected_claims = set()
    crit_cnt = 0
    high_cnt = 0
    for item in open_items_for_dist:
        w = SEVERITY_WEIGHTS[item["severity"]]
        if item["severity"] == DebtSeverity.critical:
            crit_cnt += 1
        elif item["severity"] == DebtSeverity.high:
            high_cnt += 1
        if item["claim_id"]:
            affected_claims.add(item["claim_id"])
        doc_key = item["document_title"] or "Unlinked / Org-wide"
        c_d, p_d = doc_map.get(doc_key, (0, 0))
        doc_map[doc_key] = (c_d + 1, p_d + w)
        subj_key = item["subject"] or "General"
        c_s, p_s = subj_map.get(subj_key, (0, 0))
        subj_map[subj_key] = (c_s + 1, p_s + w)

    by_doc = [
        DebtDistributionItem(label=k, open_count=v[0], weighted_points=v[1])
        for k, v in sorted(doc_map.items(), key=lambda kv: kv[1][1], reverse=True)[:8]
    ]
    by_subj = [
        DebtDistributionItem(label=k, open_count=v[0], weighted_points=v[1])
        for k, v in sorted(subj_map.items(), key=lambda kv: kv[1][1], reverse=True)[:8]
    ]

    snaps = list_debt_snapshots(db, user, org_id, limit=2)
    prev_score: Optional[float] = None
    delta: Optional[float] = None
    if len(snaps) >= 2:
        prev_score = snaps[1].overall_score
        delta = round(snaps[0].overall_score - prev_score, 2)
    elif len(snaps) == 1:
        prev_score = snaps[0].overall_score
        delta = round(score - prev_score, 2)

    return KnowledgeDebtSummaryResponse(
        org_id=org_id,
        has_knowledge_records=has_records,
        overall_score=score,
        health_band=_health_band(score, has_records),
        raw_weighted_points=raw_points,
        total_open_items=len(open_pairs),
        total_resolved_items=total_resolved,
        affected_claims_count=len(affected_claims),
        critical_count=crit_cnt,
        high_count=high_cnt,
        stale_claims_count=counts["stale_claims_count"],
        verified_claims_count=counts["verified_claims"],
        previous_score=prev_score,
        score_delta=delta,
        has_historical_comparison=len(snaps) >= 2,
        methodology_summary=(
            "Deterministic weighted ratio: sum(severity weights: critical=10, high=6, medium=3, low=1) "
            "over max((claims + documents + decisions) * 10, 20), capped at 100.0."
        ),
        severity_thresholds=SEVERITY_THRESHOLDS,
        categories=cat_breakdown,
        by_document=by_doc,
        by_subject=by_subj,
    )


def list_debt_items(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    category: Optional[DebtCategory] = None,
    severity: Optional[DebtSeverity] = None,
    status_filter: Optional[DebtStatus] = None,
    document_id: Optional[UUID] = None,
    subject: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> KnowledgeDebtListResponse:
    get_organization(db, user, org_id)
    items = _fetch_debt_items(db, org_id)

    if category:
        items = [i for i in items if i.category == category]
    if severity:
        items = [i for i in items if i.severity == severity]
    if status_filter:
        items = [i for i in items if i.status == status_filter]
    if document_id:
        items = [i for i in items if i.document_id == document_id]
    if subject and subject.strip():
        s_low = subject.strip().lower()
        items = [i for i in items if (i.subject or "").lower() == s_low]
    if search and search.strip():
        q = search.strip().lower()
        items = [
            i
            for i in items
            if q in i.title.lower()
            or q in i.reason.lower()
            or q in (i.claim_key or "").lower()
            or q in (i.document_title or "").lower()
            or q in (i.subject or "").lower()
        ]

    total = len(items)
    sliced = items[offset : offset + limit]
    return KnowledgeDebtListResponse(items=sliced, total=total, limit=limit, offset=offset)


def get_debt_item(db: Session, user: AuthenticatedUser, org_id: UUID, debt_id: UUID) -> KnowledgeDebtItemResponse:
    get_organization(db, user, org_id)
    items = _fetch_debt_items(db, org_id)
    found = next((i for i in items if i.id == debt_id), None)
    if not found:
        raise HTTPException(status_code=404, detail="Knowledge debt item not found.")
    return found


def assign_debt_item(
    db: Session, user: AuthenticatedUser, org_id: UUID, debt_id: UUID, payload: DebtAssignRequest
) -> KnowledgeDebtItemResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    row = (
        db.execute(
            text("SELECT id, status::text AS status FROM public.knowledge_debt_items WHERE id = :did AND org_id = :org_id"),
            {"did": str(debt_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Knowledge debt item not found.")
    if row["status"] == "resolved":
        raise HTTPException(status_code=400, detail="Cannot assign an already resolved debt item.")

    assignee_email = db.execute(
        text(
            """
            SELECT p.email
            FROM public.organization_members m
            JOIN public.profiles p ON p.id = m.user_id
            WHERE m.org_id = :org_id AND m.user_id = :uid
            """
        ),
        {"org_id": str(org_id), "uid": str(payload.assignee_user_id)},
    ).scalar()
    if not assignee_email:
        raise HTTPException(status_code=404, detail="Assignee is not a member of this organization.")

    if row["status"] == "open":
        db.execute(
            text("UPDATE public.knowledge_debt_items SET status = 'in_progress' WHERE id = :did AND org_id = :org_id"),
            {"did": str(debt_id), "org_id": str(org_id)},
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'debt_assigned', 'other', :did, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "did": str(debt_id),
            "meta": json.dumps(
                {
                    "assigned_to": str(payload.assignee_user_id),
                    "assigned_to_email": assignee_email,
                    "notes": payload.notes,
                }
            ),
        },
    )
    return get_debt_item(db, user, org_id, debt_id)


def update_debt_remediation(
    db: Session, user: AuthenticatedUser, org_id: UUID, debt_id: UUID, payload: DebtRemediationRequest
) -> KnowledgeDebtItemResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    row = (
        db.execute(
            text("SELECT id, debt_type::text AS debt_type, details, status::text AS status FROM public.knowledge_debt_items WHERE id = :did AND org_id = :org_id"),
            {"did": str(debt_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Knowledge debt item not found.")

    if payload.status == DebtStatus.resolved:
        meta = _parse_details(row["details"], row["debt_type"])
        fp = meta.get("fingerprint")
        if fp:
            candidates, _ = _detect_candidates(db, org_id)
            still_active = next((c for c in candidates if c.fingerprint == fp), None)
            if still_active:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"Cannot mark debt item resolved while the underlying issue persists: "
                        f"{still_active.reason} {still_active.recommended_action}"
                    ),
                )
        db.execute(
            text("UPDATE public.knowledge_debt_items SET status = 'resolved', resolved_at = now() WHERE id = :did AND org_id = :org_id"),
            {"did": str(debt_id), "org_id": str(org_id)},
        )
        action_name = "debt_resolved"
    else:
        db.execute(
            text("UPDATE public.knowledge_debt_items SET status = CAST(:st AS public.work_item_status), resolved_at = NULL WHERE id = :did AND org_id = :org_id"),
            {"did": str(debt_id), "org_id": str(org_id), "st": payload.status.value},
        )
        action_name = "debt_remediation_updated"

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, :act, 'other', :did, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "act": action_name,
            "did": str(debt_id),
            "meta": json.dumps({"status": payload.status.value, "notes": payload.notes}),
        },
    )
    return get_debt_item(db, user, org_id, debt_id)


def list_debt_snapshots(
    db: Session, user: AuthenticatedUser, org_id: UUID, limit: int = 30
) -> List[DebtSnapshotResponse]:
    get_organization(db, user, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT id, captured_at, overall_score, score_breakdown,
                       open_contradiction_count, stale_claim_count, missing_evidence_count,
                       coverage_gap_count, undocumented_decision_count, expired_policy_count, notes
                FROM public.knowledge_debt_snapshots
                WHERE org_id = :org_id
                ORDER BY captured_at DESC
                LIMIT :lim
                """
            ),
            {"org_id": str(org_id), "lim": limit},
        )
        .mappings()
        .all()
    )
    return [
        DebtSnapshotResponse(
            id=r["id"],
            captured_at=r["captured_at"],
            overall_score=float(r["overall_score"]),
            score_breakdown=r["score_breakdown"] or {},
            open_contradiction_count=r["open_contradiction_count"],
            stale_claim_count=r["stale_claim_count"],
            missing_evidence_count=r["missing_evidence_count"],
            coverage_gap_count=r["coverage_gap_count"],
            undocumented_decision_count=r["undocumented_decision_count"],
            expired_policy_count=r["expired_policy_count"],
            notes=r["notes"],
        )
        for r in rows
    ]
