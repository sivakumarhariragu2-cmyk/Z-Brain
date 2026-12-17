import json
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, get_llm_provider
from app.core.security import AuthenticatedUser
from app.schemas.claims import ClaimCreateRequest, ClaimKind, ClaimLifecycleStatus
from app.schemas.gap_interviews import (
    CandidateClaimItem,
    GapCategory,
    GapInterviewMetricsResponse,
    GapListResponse,
    GapSeverity,
    GapStatus,
    InterviewCreateRequest,
    InterviewDetailResponse,
    InterviewQuestionItem,
    InterviewResponseItem,
    InterviewStatus,
    InterviewType,
    InterviewUpdateRequest,
    KnowledgeGapResponse,
    QuestionCreateRequest,
    QuestionStatus,
    QuestionStatusRequest,
    ResponseCreateRequest,
)
from app.services import claims as claim_service
from app.services import documents as doc_service
from app.services.orgs import ensure_profile, get_organization

ALLOWED_INTERVIEW_TRANSITIONS: Dict[InterviewStatus, List[InterviewStatus]] = {
    InterviewStatus.draft: [InterviewStatus.scheduled, InterviewStatus.in_progress, InterviewStatus.cancelled],
    InterviewStatus.scheduled: [InterviewStatus.in_progress, InterviewStatus.cancelled],
    InterviewStatus.in_progress: [InterviewStatus.completed, InterviewStatus.cancelled],
    InterviewStatus.completed: [],
    InterviewStatus.cancelled: [],
}

SEVERITY_SCORES: Dict[GapSeverity, int] = {
    GapSeverity.critical: 95,
    GapSeverity.high: 75,
    GapSeverity.medium: 50,
    GapSeverity.low: 25,
}


def _require_editor_plus(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Editor, admin, or owner role is required for Gap Interviews.",
        )


def _validate_org_member(db: Session, org_id: UUID, user_id: Optional[UUID], label: str) -> None:
    if user_id is None:
        return
    ok = db.execute(
        text("SELECT 1 FROM public.organization_members WHERE org_id = :o AND user_id = :u"),
        {"o": str(org_id), "u": str(user_id)},
    ).scalar()
    if not ok:
        raise HTTPException(status_code=404, detail=f"{label} is not a member of this organization.")


def _infer_gap_meta(title: str, description: Optional[str], stored_meta: Dict[str, Any]) -> Dict[str, Any]:
    cat_val = stored_meta.get("category")
    if cat_val not in GapCategory._value2member_map_:
        low = f"{title} {description or ''}".lower()
        if "contradict" in low or "conflict" in low:
            cat_val = GapCategory.contradiction_gap.value
        elif "owner" in low or "escalat" in low:
            cat_val = GapCategory.missing_ownership.value
        elif "decision" in low:
            cat_val = GapCategory.missing_decision.value
        elif "policy" in low or "refund" in low or "compliance" in low:
            cat_val = GapCategory.missing_policy.value
        elif "process" in low or "workflow" in low or "step" in low:
            cat_val = GapCategory.missing_process.value
        else:
            cat_val = GapCategory.missing_operational.value

    sev_val = stored_meta.get("severity")
    if sev_val not in GapSeverity._value2member_map_:
        sev_val = GapSeverity.high.value if cat_val in ("contradiction_gap", "missing_policy") else GapSeverity.medium.value

    sev = GapSeverity(sev_val)
    return {
        "category": GapCategory(cat_val),
        "severity": sev,
        "priority_score": int(stored_meta.get("priority_score") or SEVERITY_SCORES[sev]),
        "reason": stored_meta.get("reason") or (description or f"Knowledge gap identified: {title}"),
        "business_impact": stored_meta.get("business_impact") or "Unresolved gap creates operational ambiguity or knowledge debt.",
        "affected_refs": stored_meta.get("affected_refs") or [],
        "recommended_questions": stored_meta.get("recommended_questions") or [
            f"What is the authoritative rule or procedure for '{title}'?",
            "Who owns maintenance and approvals for this area?",
            "What exceptions or escalation paths apply?",
        ],
    }


def refresh_gaps(db: Session, user: AuthenticatedUser, org_id: UUID) -> GapListResponse:
    """Scan actual org records for missing knowledge across 6 categories without creating duplicates."""
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    existing_titles = {
        r.strip().lower()
        for r in db.execute(
            text("SELECT title FROM public.knowledge_gaps WHERE org_id = :o"),
            {"o": str(org_id)},
        ).scalars().all()
    }

    candidates: List[Dict[str, Any]] = []

    # 1. Contradiction-related gaps
    for r in db.execute(
        text(
            """
            SELECT x.id, x.contradiction_type::text AS ctype, x.severity::text AS severity, x.description,
                   ca.claim_key AS key_a, cb.claim_key AS key_b
            FROM public.contradictions x
            LEFT JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
            LEFT JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
            LEFT JOIN public.claims ca ON ca.id = cva.claim_id
            LEFT JOIN public.claims cb ON cb.id = cvb.claim_id
            WHERE x.org_id = :o AND x.status IN ('open', 'reviewing', 'confirmed')
            """
        ),
        {"o": str(org_id)},
    ).mappings().all():
        title = f"Resolve {r['ctype']} contradiction: {r['key_a'] or 'Claim A'} vs {r['key_b'] or 'Claim B'}"
        candidates.append(
            {
                "title": title,
                "description": r["description"],
                "category": GapCategory.contradiction_gap.value,
                "severity": r["severity"] if r["severity"] in GapSeverity._value2member_map_ else "high",
                "reason": "Unresolved contradiction requires an authoritative human clarification.",
                "business_impact": "Answers and decisions referencing these claims remain disputed.",
                "affected_refs": [str(r["id"])],
            }
        )

    # 2. Missing decision knowledge (decisions with 0 links)
    for r in db.execute(
        text(
            """
            SELECT d.id, d.title
            FROM public.decisions d
            WHERE d.org_id = :o
              AND NOT EXISTS (SELECT 1 FROM public.decision_links dl WHERE dl.decision_id = d.id AND dl.org_id = :o)
            """
        ),
        {"o": str(org_id)},
    ).mappings().all():
        title = f"Document rationale and evidence for decision: {r['title']}"
        candidates.append(
            {
                "title": title[:290],
                "description": f"Decision '{r['title']}' has no linked claims or supporting documents.",
                "category": GapCategory.missing_decision.value,
                "severity": "medium",
                "reason": "Recorded decision lacks traceable supporting evidence or owner context.",
                "business_impact": "Future audits and blast-radius analyses cannot trace why this decision was made.",
                "affected_refs": [str(r["id"])],
            }
        )

    # 3. Missing policy / process knowledge (ready docs with 0 claims)
    for r in db.execute(
        text(
            """
            SELECT d.id, d.title
            FROM public.documents d
            WHERE d.org_id = :o AND d.status = 'ready'
              AND NOT EXISTS (
                  SELECT 1 FROM public.document_versions dv
                  JOIN public.evidence_spans es ON es.document_version_id = dv.id
                  WHERE dv.document_id = d.id AND dv.org_id = :o
              )
            """
        ),
        {"o": str(org_id)},
    ).mappings().all():
        low_t = r["title"].lower()
        cat = GapCategory.missing_process.value if ("process" in low_t or "sop" in low_t or "runbook" in low_t) else GapCategory.missing_policy.value
        title = f"Capture structured rules from undocumented source: {r['title']}"
        candidates.append(
            {
                "title": title[:290],
                "description": f"Document '{r['title']}' is ready but has zero verified structured claims.",
                "category": cat,
                "severity": "medium",
                "reason": "Source document has not yielded structured claims or process steps.",
                "business_impact": "Knowledge answers and policy simulations cannot rely on unextracted rules.",
                "affected_refs": [str(r["id"])],
            }
        )

    # 4. Missing ownership knowledge (claims without owner_id)
    unowned = db.execute(
        text(
            """
            SELECT c.id, c.claim_key
            FROM public.claims c
            JOIN public.claim_versions cv ON cv.id = c.current_version_id
            WHERE c.org_id = :o AND cv.owner_id IS NULL AND c.lifecycle_status NOT IN ('superseded', 'retired', 'expired')
            LIMIT 5
            """
        ),
        {"o": str(org_id)},
    ).mappings().all()
    if unowned:
        keys = ", ".join(u["claim_key"] for u in unowned)
        candidates.append(
            {
                "title": f"Assign accountable owners for unowned claims ({keys})"[:290],
                "description": f"Claims {keys} have no assigned owner_id.",
                "category": GapCategory.missing_ownership.value,
                "severity": "medium",
                "reason": "Active or proposed claims lack an accountable subject-matter owner.",
                "business_impact": "Escalation paths and periodic review accountability are unclear.",
                "affected_refs": [str(u["id"]) for u in unowned],
            }
        )

    # 5. Missing operational knowledge (unanswered / low-confidence answers)
    for r in db.execute(
        text(
            """
            SELECT ka.id, kq.question_text
            FROM public.knowledge_answers ka
            JOIN public.knowledge_queries kq ON kq.id = ka.query_id
            WHERE ka.org_id = :o
              AND (
                  ka.confidence < 0.35
                  OR NOT EXISTS (SELECT 1 FROM public.answer_citations ac WHERE ac.answer_id = ka.id)
              )
            ORDER BY ka.created_at DESC
            LIMIT 5
            """
        ),
        {"o": str(org_id)},
    ).mappings().all():
        title = f"Answer unanswered operational question: {r['question_text'][:180]}"
        candidates.append(
            {
                "title": title[:290],
                "description": f"Knowledge Answers reported insufficient evidence for: {r['question_text']}",
                "category": GapCategory.missing_operational.value,
                "severity": "high",
                "reason": "Users asked this operational question but existing documents had insufficient evidence.",
                "business_impact": "Employees cannot get verified answers on this operational topic.",
                "affected_refs": [str(r["id"])],
            }
        )

    for c in candidates:
        if c["title"].strip().lower() in existing_titles:
            continue
        existing_titles.add(c["title"].strip().lower())
        gid = uuid4()
        db.execute(
            text(
                """
                INSERT INTO public.knowledge_gaps (id, org_id, title, description, status)
                VALUES (:id, :o, :title, :desc, 'open')
                """
            ),
            {"id": str(gid), "o": str(org_id), "title": c["title"], "desc": c["description"]},
        )
        db.execute(
            text(
                "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
                "VALUES (:o, :a, 'gap_identified', 'other', :gid, CAST(:meta AS jsonb))"
            ),
            {"o": str(org_id), "a": str(user.id), "gid": str(gid), "meta": json.dumps(c)},
        )

    return list_gaps(db, user, org_id)


def list_gaps(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    category: Optional[GapCategory] = None,
    severity: Optional[GapSeverity] = None,
    status_filter: Optional[GapStatus] = None,
    search: Optional[str] = None,
    limit: int = 50,
    offset: int = 0,
) -> GapListResponse:
    get_organization(db, user, org_id)

    member_emails = db.execute(
        text(
            """
            SELECT p.email
            FROM public.organization_members m
            JOIN public.profiles p ON p.id = m.user_id
            WHERE m.org_id = :o AND m.role IN ('owner', 'admin', 'editor', 'reviewer')
            ORDER BY m.created_at ASC
            LIMIT 5
            """
        ),
        {"o": str(org_id)},
    ).scalars().all()

    rows = (
        db.execute(
            text(
                """
                SELECT g.id, g.org_id, g.title, g.description, g.status::text AS status, g.created_at,
                       (SELECT COUNT(*) FROM public.gap_interviews gi WHERE gi.gap_id = g.id AND gi.org_id = :o) AS interview_count,
                       (
                           SELECT COUNT(*)
                           FROM public.interview_responses ir
                           JOIN public.interview_questions iq ON iq.id = ir.question_id
                           JOIN public.gap_interviews gi ON gi.id = iq.interview_id
                           WHERE gi.gap_id = g.id AND ir.captured_claim_id IS NOT NULL
                       ) AS approved_claims_count,
                       (
                           SELECT a.metadata
                           FROM public.audit_logs a
                           WHERE a.org_id = :o AND a.entity_id = g.id AND a.action = 'gap_identified'
                           ORDER BY a.created_at DESC
                           LIMIT 1
                       ) AS gap_meta
                FROM public.knowledge_gaps g
                WHERE g.org_id = :o
                ORDER BY g.created_at DESC
                """
            ),
            {"o": str(org_id)},
        )
        .mappings()
        .all()
    )

    items: List[KnowledgeGapResponse] = []
    for r in rows:
        meta = _infer_gap_meta(r["title"], r["description"], r["gap_meta"] or {})
        st_val = r["status"] if r["status"] in GapStatus._value2member_map_ else GapStatus.open.value
        items.append(
            KnowledgeGapResponse(
                id=r["id"],
                org_id=r["org_id"],
                title=r["title"],
                description=r["description"],
                category=meta["category"],
                severity=meta["severity"],
                priority_score=meta["priority_score"],
                reason=meta["reason"],
                business_impact=meta["business_impact"],
                status=GapStatus(st_val),
                affected_refs=meta["affected_refs"],
                recommended_questions=meta["recommended_questions"],
                suggested_participants=list(member_emails),
                interview_count=int(r["interview_count"] or 0),
                approved_claims_count=int(r["approved_claims_count"] or 0),
                created_at=r["created_at"],
            )
        )

    items.sort(key=lambda g: g.priority_score, reverse=True)
    if category:
        items = [g for g in items if g.category == category]
    if severity:
        items = [g for g in items if g.severity == severity]
    if status_filter:
        items = [g for g in items if g.status == status_filter]
    if search and search.strip():
        q = search.strip().lower()
        items = [g for g in items if q in g.title.lower() or q in (g.description or "").lower()]

    total = len(items)
    return GapListResponse(items=items[offset : offset + limit], total=total, limit=limit, offset=offset)


def resolve_gap(db: Session, user: AuthenticatedUser, org_id: UUID, gap_id: UUID) -> KnowledgeGapResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    exists = db.execute(
        text("SELECT 1 FROM public.knowledge_gaps WHERE id = :gid AND org_id = :o"),
        {"gid": str(gap_id), "o": str(org_id)},
    ).scalar()
    if not exists:
        raise HTTPException(status_code=404, detail="Knowledge gap not found.")

    completed_with_claims = db.execute(
        text(
            """
            SELECT COUNT(*)
            FROM public.interview_responses ir
            JOIN public.interview_questions iq ON iq.id = ir.question_id
            JOIN public.gap_interviews gi ON gi.id = iq.interview_id
            WHERE gi.gap_id = :gid
              AND gi.org_id = :o
              AND gi.status = 'completed'
              AND ir.captured_claim_id IS NOT NULL
            """
        ),
        {"gid": str(gap_id), "o": str(org_id)},
    ).scalar() or 0

    if int(completed_with_claims) < 1:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot resolve gap until at least one interview is completed and an extracted claim has been submitted to the Claim Ledger.",
        )

    db.execute(
        text("UPDATE public.knowledge_gaps SET status = 'resolved' WHERE id = :gid AND org_id = :o"),
        {"gid": str(gap_id), "o": str(org_id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'gap_resolved', 'other', :gid, CAST(:meta AS jsonb))"
        ),
        {"o": str(org_id), "a": str(user.id), "gid": str(gap_id), "meta": json.dumps({"captured_claims": int(completed_with_claims)})},
    )
    res = list_gaps(db, user, org_id, limit=200)
    return next(g for g in res.items if g.id == gap_id)


def _derive_interview_audit(db: Session, org_id: UUID, interview_id: UUID) -> Tuple[Dict[str, Any], Dict[str, str], Dict[str, Dict[str, Any]], List[CandidateClaimItem]]:
    rows = (
        db.execute(
            text(
                """
                SELECT action, metadata, created_at
                FROM public.audit_logs
                WHERE org_id = :o AND entity_id = :iid AND action LIKE 'interview_%'
                ORDER BY created_at ASC
                """
            ),
            {"o": str(org_id), "iid": str(interview_id)},
        )
        .mappings()
        .all()
    )
    meta: Dict[str, Any] = {}
    q_status: Dict[str, str] = {}
    resp_extra: Dict[str, Dict[str, Any]] = {}
    candidates: Dict[str, CandidateClaimItem] = {}

    for r in rows:
        m = r["metadata"] or {}
        act = r["action"]
        if act in ("interview_created", "interview_updated"):
            for k in ("description", "interview_type", "priority"):
                if m.get(k) is not None:
                    meta[k] = m[k]
        elif act == "interview_question_status":
            if m.get("question_id") and m.get("status"):
                q_status[str(m["question_id"])] = m["status"]
        elif act == "interview_response_saved":
            if m.get("response_id"):
                resp_extra[str(m["response_id"])] = {
                    "notes": m.get("notes"),
                    "supporting_document_id": m.get("supporting_document_id"),
                }
        elif act == "interview_claims_extracted":
            for c in m.get("candidates", []):
                candidates[c["candidate_id"]] = CandidateClaimItem(**c)

    for r in rows:
        if r["action"] == "interview_claim_approved":
            m = r["metadata"] or {}
            cid = m.get("candidate_id")
            if cid and cid in candidates:
                candidates[cid].status = "submitted_to_ledger"
                if m.get("claim_id"):
                    candidates[cid].created_claim_id = UUID(str(m["claim_id"]))

    return meta, q_status, resp_extra, list(candidates.values())


def get_interview_detail(db: Session, user: AuthenticatedUser, org_id: UUID, interview_id: UUID) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    row = (
        db.execute(
            text(
                """
                SELECT gi.id, gi.org_id, gi.gap_id, g.title AS gap_title, gi.title,
                       gi.status::text AS status, gi.interviewer_id, p1.email AS interviewer_email,
                       gi.interviewee_id, p2.email AS interviewee_email,
                       gi.scheduled_at, gi.completed_at, gi.created_at
                FROM public.gap_interviews gi
                LEFT JOIN public.knowledge_gaps g ON g.id = gi.gap_id
                LEFT JOIN public.profiles p1 ON p1.id = gi.interviewer_id
                LEFT JOIN public.profiles p2 ON p2.id = gi.interviewee_id
                WHERE gi.id = :iid AND gi.org_id = :o
                """
            ),
            {"iid": str(interview_id), "o": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=404, detail="Interview not found.")

    meta, q_status_map, resp_extra, candidates = _derive_interview_audit(db, org_id, interview_id)
    q_rows = (
        db.execute(
            text(
                """
                SELECT id, interview_id, gap_id, prompt, sort_order, created_at
                FROM public.interview_questions
                WHERE interview_id = :iid AND org_id = :o
                ORDER BY sort_order ASC, created_at ASC
                """
            ),
            {"iid": str(interview_id), "o": str(org_id)},
        )
        .mappings()
        .all()
    )

    ai_q_ids = {
        str(m.get("question_id"))
        for m in db.execute(
            text("SELECT metadata FROM public.audit_logs WHERE org_id = :o AND entity_id = :iid AND action = 'interview_ai_question'"),
            {"o": str(org_id), "iid": str(interview_id)},
        ).scalars().all()
        if isinstance(m, dict)
    }

    questions: List[InterviewQuestionItem] = []
    for qr in q_rows:
        r_rows = (
            db.execute(
                text(
                    """
                    SELECT ir.id, ir.question_id, ir.answer_text, ir.captured_claim_id,
                           ir.responder_id, p.email AS responder_email, ir.created_at
                    FROM public.interview_responses ir
                    LEFT JOIN public.profiles p ON p.id = ir.responder_id
                    WHERE ir.question_id = :qid AND ir.org_id = :o
                    ORDER BY ir.created_at ASC
                    """
                ),
                {"qid": str(qr["id"]), "o": str(org_id)},
            )
            .mappings()
            .all()
        )
        resps: List[InterviewResponseItem] = []
        for rr in r_rows:
            ex = resp_extra.get(str(rr["id"]), {})
            sup_doc = UUID(ex["supporting_document_id"]) if ex.get("supporting_document_id") else None
            resps.append(
                InterviewResponseItem(
                    id=rr["id"],
                    question_id=rr["question_id"],
                    answer_text=rr["answer_text"],
                    notes=ex.get("notes"),
                    supporting_document_id=sup_doc,
                    captured_claim_id=rr["captured_claim_id"],
                    responder_id=rr["responder_id"],
                    responder_email=rr["responder_email"],
                    created_at=rr["created_at"],
                )
            )
        default_qst = QuestionStatus.answered if resps else QuestionStatus.unanswered
        qst_str = q_status_map.get(str(qr["id"]), default_qst.value)
        qst = QuestionStatus(qst_str) if qst_str in QuestionStatus._value2member_map_ else default_qst
        questions.append(
            InterviewQuestionItem(
                id=qr["id"],
                interview_id=qr["interview_id"],
                gap_id=qr["gap_id"],
                prompt=qr["prompt"],
                sort_order=qr["sort_order"],
                is_ai_generated=str(qr["id"]) in ai_q_ids,
                status=qst,
                responses=resps,
                created_at=qr["created_at"],
            )
        )

    itype = meta.get("interview_type", InterviewType.process_discovery.value)
    prio = meta.get("priority", GapSeverity.medium.value)
    return InterviewDetailResponse(
        id=row["id"],
        org_id=row["org_id"],
        gap_id=row["gap_id"],
        gap_title=row["gap_title"],
        title=row["title"],
        description=meta.get("description"),
        interview_type=InterviewType(itype) if itype in InterviewType._value2member_map_ else InterviewType.process_discovery,
        priority=GapSeverity(prio) if prio in GapSeverity._value2member_map_ else GapSeverity.medium,
        status=InterviewStatus(row["status"]),
        interviewer_id=row["interviewer_id"],
        interviewer_email=row["interviewer_email"],
        interviewee_id=row["interviewee_id"],
        interviewee_email=row["interviewee_email"],
        scheduled_at=row["scheduled_at"],
        completed_at=row["completed_at"],
        created_at=row["created_at"],
        questions=questions,
        candidates=candidates,
    )


def list_interviews(
    db: Session, user: AuthenticatedUser, org_id: UUID, status_filter: Optional[InterviewStatus] = None
) -> List[InterviewDetailResponse]:
    get_organization(db, user, org_id)
    query = "SELECT id FROM public.gap_interviews WHERE org_id = :o"
    params: Dict[str, Any] = {"o": str(org_id)}
    if status_filter:
        query += " AND status = CAST(:st AS public.interview_status)"
        params["st"] = status_filter.value
    query += " ORDER BY created_at DESC"
    ids = db.execute(text(query), params).scalars().all()
    return [get_interview_detail(db, user, org_id, iid) for iid in ids]


def create_interview(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: InterviewCreateRequest
) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    if payload.gap_id:
        g_ok = db.execute(
            text("SELECT 1 FROM public.knowledge_gaps WHERE id = :gid AND org_id = :o"),
            {"gid": str(payload.gap_id), "o": str(org_id)},
        ).scalar()
        if not g_ok:
            raise HTTPException(status_code=404, detail="Knowledge gap not found in this organization.")

    _validate_org_member(db, org_id, payload.interviewer_id, "Interviewer")
    _validate_org_member(db, org_id, payload.interviewee_id, "Interviewee")

    iid = uuid4()
    initial_status = InterviewStatus.scheduled.value if payload.scheduled_at else InterviewStatus.draft.value
    db.execute(
        text(
            """
            INSERT INTO public.gap_interviews (
                id, org_id, gap_id, title, status, interviewee_id, interviewer_id, scheduled_at
            )
            VALUES (
                :id, :o, :gid, :title, CAST(:st AS public.interview_status), :ee, :er, :sched
            )
            """
        ),
        {
            "id": str(iid),
            "o": str(org_id),
            "gid": str(payload.gap_id) if payload.gap_id else None,
            "title": payload.title.strip(),
            "st": initial_status,
            "ee": str(payload.interviewee_id) if payload.interviewee_id else None,
            "er": str(payload.interviewer_id or user.id),
            "sched": payload.scheduled_at,
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'interview_created', 'other', :iid, CAST(:meta AS jsonb))"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(iid),
            "meta": json.dumps(
                {
                    "description": payload.description,
                    "interview_type": payload.interview_type.value,
                    "priority": payload.priority.value,
                    "status": initial_status,
                }
            ),
        },
    )
    return get_interview_detail(db, user, org_id, iid)


def update_interview(
    db: Session, user: AuthenticatedUser, org_id: UUID, interview_id: UUID, payload: InterviewUpdateRequest
) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    cur = get_interview_detail(db, user, org_id, interview_id)
    _validate_org_member(db, org_id, payload.interviewer_id, "Interviewer")
    _validate_org_member(db, org_id, payload.interviewee_id, "Interviewee")

    new_status = payload.status or cur.status
    if payload.status and payload.status != cur.status:
        if payload.status not in ALLOWED_INTERVIEW_TRANSITIONS[cur.status]:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid interview transition from '{cur.status.value}' to '{payload.status.value}'.",
            )

    db.execute(
        text(
            """
            UPDATE public.gap_interviews
            SET title = COALESCE(:title, title),
                interviewer_id = COALESCE(:er, interviewer_id),
                interviewee_id = COALESCE(:ee, interviewee_id),
                scheduled_at = COALESCE(:sched, scheduled_at),
                status = CAST(:st AS public.interview_status),
                completed_at = CASE WHEN :st = 'completed' THEN now() ELSE completed_at END
            WHERE id = :iid AND org_id = :o
            """
        ),
        {
            "iid": str(interview_id),
            "o": str(org_id),
            "title": payload.title.strip() if payload.title else None,
            "er": str(payload.interviewer_id) if payload.interviewer_id else None,
            "ee": str(payload.interviewee_id) if payload.interviewee_id else None,
            "sched": payload.scheduled_at,
            "st": new_status.value,
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'interview_updated', 'other', :iid, CAST(:meta AS jsonb))"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(interview_id),
            "meta": json.dumps(
                {
                    "status": new_status.value,
                    "description": payload.description,
                    "interview_type": payload.interview_type.value if payload.interview_type else None,
                    "priority": payload.priority.value if payload.priority else None,
                }
            ),
        },
    )
    return get_interview_detail(db, user, org_id, interview_id)


def add_question(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    interview_id: UUID,
    payload: QuestionCreateRequest,
    is_ai: bool = False,
) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    iv = get_interview_detail(db, user, org_id, interview_id)
    if iv.status in (InterviewStatus.completed, InterviewStatus.cancelled):
        raise HTTPException(status_code=400, detail="Cannot add questions to a completed or cancelled interview.")

    next_order = payload.sort_order if payload.sort_order is not None else (len(iv.questions) + 1)
    qid = uuid4()
    db.execute(
        text(
            """
            INSERT INTO public.interview_questions (id, org_id, interview_id, gap_id, prompt, sort_order)
            VALUES (:id, :o, :iid, :gid, :prompt, :ord)
            """
        ),
        {
            "id": str(qid),
            "o": str(org_id),
            "iid": str(interview_id),
            "gid": str(iv.gap_id) if iv.gap_id else None,
            "prompt": payload.prompt.strip(),
            "ord": next_order,
        },
    )
    if is_ai:
        db.execute(
            text(
                "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
                "VALUES (:o, :a, 'interview_ai_question', 'other', :iid, CAST(:meta AS jsonb))"
            ),
            {"o": str(org_id), "a": str(user.id), "iid": str(interview_id), "meta": json.dumps({"question_id": str(qid)})},
        )
    return get_interview_detail(db, user, org_id, interview_id)


def generate_ai_questions(db: Session, user: AuthenticatedUser, org_id: UUID, interview_id: UUID) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    iv = get_interview_detail(db, user, org_id, interview_id)

    claims_ctx = db.execute(
        text(
            """
            SELECT c.claim_key, cv.statement
            FROM public.claims c
            JOIN public.claim_versions cv ON cv.id = c.current_version_id
            WHERE c.org_id = :o
            ORDER BY c.created_at DESC LIMIT 8
            """
        ),
        {"o": str(org_id)},
    ).mappings().all()

    try:
        llm = get_llm_provider()
        data = llm.generate_json(
            "You are a senior enterprise knowledge interviewer. Return JSON: {\"questions\": [\"...\"]}. "
            "Generate 3 concise, targeted interview questions for the knowledge gap. Avoid repeating existing facts.",
            json.dumps(
                {
                    "interview_title": iv.title,
                    "gap_title": iv.gap_title,
                    "description": iv.description,
                    "existing_questions": [q.prompt for q in iv.questions],
                    "existing_claims": [dict(c) for c in claims_ctx],
                }
            ),
        )
    except AIProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"AI question generation unavailable: {exc}. You may add manual questions instead.",
        ) from exc

    qs = [str(q).strip() for q in (data.get("questions") or []) if str(q).strip()]
    if not qs:
        raise HTTPException(status_code=502, detail="AI returned no valid interview questions.")

    for q_text in qs[:5]:
        add_question(db, user, org_id, interview_id, QuestionCreateRequest(prompt=q_text), is_ai=True)
    return get_interview_detail(db, user, org_id, interview_id)


def update_question_status(
    db: Session, user: AuthenticatedUser, org_id: UUID, question_id: UUID, payload: QuestionStatusRequest
) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    iid = db.execute(
        text("SELECT interview_id FROM public.interview_questions WHERE id = :qid AND org_id = :o"),
        {"qid": str(question_id), "o": str(org_id)},
    ).scalar()
    if not iid:
        raise HTTPException(status_code=404, detail="Interview question not found.")

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'interview_question_status', 'other', :iid, CAST(:meta AS jsonb))"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(iid),
            "meta": json.dumps({"question_id": str(question_id), "status": payload.status.value}),
        },
    )
    return get_interview_detail(db, user, org_id, iid)


def save_response(
    db: Session, user: AuthenticatedUser, org_id: UUID, question_id: UUID, payload: ResponseCreateRequest
) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    iid = db.execute(
        text("SELECT interview_id FROM public.interview_questions WHERE id = :qid AND org_id = :o"),
        {"qid": str(question_id), "o": str(org_id)},
    ).scalar()
    if not iid:
        raise HTTPException(status_code=404, detail="Interview question not found.")

    if payload.supporting_document_id:
        d_ok = db.execute(
            text("SELECT 1 FROM public.documents WHERE id = :did AND org_id = :o"),
            {"did": str(payload.supporting_document_id), "o": str(org_id)},
        ).scalar()
        if not d_ok:
            raise HTTPException(status_code=404, detail="Supporting document not found in this organization.")

    rid = uuid4()
    db.execute(
        text(
            """
            INSERT INTO public.interview_responses (id, org_id, question_id, answer_text, responder_id)
            VALUES (:id, :o, :qid, :ans, :uid)
            """
        ),
        {
            "id": str(rid),
            "o": str(org_id),
            "qid": str(question_id),
            "ans": payload.answer_text.strip(),
            "uid": str(user.id),
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'interview_response_saved', 'other', :iid, CAST(:meta AS jsonb))"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(iid),
            "meta": json.dumps(
                {
                    "response_id": str(rid),
                    "question_id": str(question_id),
                    "notes": payload.notes,
                    "supporting_document_id": str(payload.supporting_document_id) if payload.supporting_document_id else None,
                }
            ),
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:o, :a, 'interview_question_status', 'other', :iid, CAST(:meta AS jsonb))"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(iid),
            "meta": json.dumps({"question_id": str(question_id), "status": payload.question_status.value}),
        },
    )
    return get_interview_detail(db, user, org_id, iid)


def extract_candidate_claims(db: Session, user: AuthenticatedUser, org_id: UUID, interview_id: UUID) -> InterviewDetailResponse:
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    iv = get_interview_detail(db, user, org_id, interview_id)
    qa_pairs = [
        {
            "question_id": str(q.id),
            "question": q.prompt,
            "response_id": str(q.responses[-1].id),
            "answer": q.responses[-1].answer_text,
        }
        for q in iv.questions
        if q.responses
    ]
    if not qa_pairs:
        raise HTTPException(status_code=400, detail="Record at least one interview response before extracting claims.")

    try:
        llm = get_llm_provider()
        raw = llm.generate_json(
            "Extract atomic factual/policy claims from interview responses. Return JSON: "
            "{\"claims\": [{\"statement\": str, \"claim_kind\": \"fact|policy|decision|metric|assumption|obligation\", "
            "\"subject\": str, \"predicate\": str, \"value\": str, \"unit\": str, \"confidence\": float, "
            "\"question_id\": str, \"response_id\": str, \"excerpt\": str}]}. "
            "Only extract statements explicitly present in the answers.",
            json.dumps({"interview": iv.title, "qa_pairs": qa_pairs}),
        )
    except AIProviderError as exc:
        raise HTTPException(status_code=503, detail=f"AI claim extraction unavailable: {exc}") from exc

    existing_claims = db.execute(
        text(
            """
            SELECT c.claim_key, cv.subject, cv.predicate, cv.value, cv.statement
            FROM public.claims c
            JOIN public.claim_versions cv ON cv.id = c.current_version_id
            WHERE c.org_id = :o AND c.lifecycle_status NOT IN ('superseded', 'retired', 'expired')
            """
        ),
        {"o": str(org_id)},
    ).mappings().all()

    candidates: List[Dict[str, Any]] = []
    for item in (raw.get("claims") or []):
        stmt = str(item.get("statement") or "").strip()
        if not stmt:
            continue
        subj = item.get("subject")
        pred = item.get("predicate")
        val = item.get("value")
        dup_warn = None
        contra_warn = None
        for ec in existing_claims:
            if subj and pred and (ec["subject"] or "").lower() == str(subj).lower() and (ec["predicate"] or "").lower() == str(pred).lower():
                if val is not None and ec["value"] is not None and str(ec["value"]).lower() != str(val).lower():
                    contra_warn = f"Potential contradiction with {ec['claim_key']} (existing value: {ec['value']})."
                else:
                    dup_warn = f"Potential duplicate of {ec['claim_key']}."
            elif stmt.lower() == (ec["statement"] or "").lower():
                dup_warn = f"Matches statement of {ec['claim_key']}."

        qid = str(item.get("question_id") or qa_pairs[0]["question_id"])
        rid = str(item.get("response_id") or qa_pairs[0]["response_id"])
        # Ensure qid/rid match actual qa_pairs
        matched = next((p for p in qa_pairs if p["response_id"] == rid), qa_pairs[0])
        excerpt = str(item.get("excerpt") or matched["answer"])[:300]
        if excerpt not in matched["answer"]:
            excerpt = matched["answer"][:300]

        kind = item.get("claim_kind", "policy")
        if kind not in ClaimKind._value2member_map_:
            kind = "policy"

        candidates.append(
            {
                "candidate_id": uuid4().hex[:12],
                "statement": stmt,
                "claim_kind": kind,
                "subject": subj,
                "predicate": pred,
                "value": str(val) if val is not None else None,
                "unit": item.get("unit"),
                "confidence": min(max(float(item.get("confidence", 0.75)), 0.0), 1.0),
                "source_question_id": matched["question_id"],
                "source_response_id": matched["response_id"],
                "source_excerpt": excerpt,
                "duplicate_warning": dup_warn,
                "contradiction_warning": contra_warn,
                "status": "pending_review",
                "created_claim_id": None,
            }
        )

    if not candidates:
        raise HTTPException(status_code=422, detail="No structured claims could be extracted from the responses.")

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:o, :a, 'interview_claims_extracted', 'other', :iid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {"o": str(org_id), "a": str(user.id), "iid": str(interview_id), "meta": json.dumps({"candidates": candidates})},
    )
    return get_interview_detail(db, user, org_id, interview_id)


def approve_candidate_claim(
    db: Session, user: AuthenticatedUser, org_id: UUID, interview_id: UUID, candidate_id: str
) -> InterviewDetailResponse:
    """Submit an extracted candidate claim into Claim Ledger as 'proposed' with interview transcript provenance."""
    get_organization(db, user, org_id)
    _require_editor_plus(db, org_id)
    ensure_profile(db, user)

    iv = get_interview_detail(db, user, org_id, interview_id)
    cand = next((c for c in iv.candidates if c.candidate_id == candidate_id), None)
    if not cand:
        raise HTTPException(status_code=404, detail="Candidate claim not found.")
    if cand.status == "submitted_to_ledger":
        raise HTTPException(status_code=400, detail="Candidate claim has already been submitted to Claim Ledger.")

    transcript_lines = [f"Interview: {iv.title}"]
    for q in iv.questions:
        transcript_lines.append(f"Q: {q.prompt}")
        for r in q.responses:
            transcript_lines.append(f"A: {r.answer_text}")
    transcript_bytes = "\n".join(transcript_lines).encode("utf-8")

    up = doc_service.upload_document(
        db, user, org_id, f"interview-{str(interview_id)[:8]}.txt", transcript_bytes
    )
    full_txt = transcript_bytes.decode("utf-8")
    idx = full_txt.find(cand.source_excerpt)
    if idx < 0:
        idx = 0
        excerpt = full_txt[: min(200, len(full_txt))]
    else:
        excerpt = cand.source_excerpt

    created = claim_service.create_claim(
        db,
        user,
        org_id,
        ClaimCreateRequest(
            statement=cand.statement,
            claim_kind=ClaimKind(cand.claim_kind),
            confidence=cand.confidence,
            subject=cand.subject,
            predicate=cand.predicate,
            value=cand.value,
            unit=cand.unit,
            document_version_id=up.version.id,
            char_start=idx,
            char_end=idx + len(excerpt),
            excerpt=excerpt,
            lifecycle_status=ClaimLifecycleStatus.proposed,
        ),
    )

    db.execute(
        text(
            "UPDATE public.interview_responses SET captured_claim_id = :cid WHERE id = :rid AND org_id = :o"
        ),
        {"cid": str(created.id), "rid": str(cand.source_response_id), "o": str(org_id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:o, :a, 'interview_claim_approved', 'other', :iid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {
            "o": str(org_id),
            "a": str(user.id),
            "iid": str(interview_id),
            "meta": json.dumps({"candidate_id": candidate_id, "claim_id": str(created.id)}),
        },
    )
    return get_interview_detail(db, user, org_id, interview_id)


def get_metrics(db: Session, user: AuthenticatedUser, org_id: UUID) -> GapInterviewMetricsResponse:
    gaps = list_gaps(db, user, org_id, limit=200).items
    interviews = list_interviews(db, user, org_id)

    by_cat: Dict[str, int] = {c.value: 0 for c in GapCategory}
    for g in gaps:
        by_cat[g.category.value] = by_cat.get(g.category.value, 0) + 1

    q_ans = 0
    q_fol = 0
    c_ext = 0
    c_app = 0
    for iv in interviews:
        for q in iv.questions:
            if q.status == QuestionStatus.answered:
                q_ans += 1
            elif q.status == QuestionStatus.needs_followup:
                q_fol += 1
        c_ext += len(iv.candidates)
        c_app += sum(1 for c in iv.candidates if c.status == "submitted_to_ledger")

    return GapInterviewMetricsResponse(
        total_gaps=len(gaps),
        open_gaps=sum(1 for g in gaps if g.status != GapStatus.resolved),
        resolved_gaps=sum(1 for g in gaps if g.status == GapStatus.resolved),
        critical_high_gaps=sum(1 for g in gaps if g.severity in (GapSeverity.critical, GapSeverity.high) and g.status != GapStatus.resolved),
        by_category=by_cat,
        total_interviews=len(interviews),
        scheduled_interviews=sum(1 for iv in interviews if iv.status == InterviewStatus.scheduled),
        completed_interviews=sum(1 for iv in interviews if iv.status == InterviewStatus.completed),
        incomplete_interviews=sum(1 for iv in interviews if iv.status in (InterviewStatus.draft, InterviewStatus.scheduled, InterviewStatus.in_progress)),
        questions_answered=q_ans,
        questions_followup=q_fol,
        claims_extracted=c_ext,
        claims_approved=c_app,
    )
