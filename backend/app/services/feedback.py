import json
from typing import Dict, List, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.claims import ClaimKind, ClaimVersionCreateRequest
from app.schemas.feedback import (
    FeedbackAnalyticsResponse,
    FeedbackApproveCorrectionRequest,
    FeedbackAssignRequest,
    FeedbackAuditItem,
    FeedbackCreateRequest,
    FeedbackItemResponse,
    FeedbackReviewRequest,
    FeedbackStatus,
    FeedbackTargetType,
    LearningRecommendation,
)
from app.services import claims as claim_service
from app.services.orgs import ensure_profile, get_organization


def _require_reviewer_plus(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'reviewer', 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewers cannot submit or modify feedback.",
        )


def _require_approver(db: Session, org_id: UUID) -> None:
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only organization owners or admins can approve corrections into active knowledge.",
        )


def _validate_target(db: Session, org_id: UUID, target_type: FeedbackTargetType, target_id: UUID) -> str:
    queries = {
        FeedbackTargetType.claim: "SELECT claim_key FROM public.claims WHERE id = :tid AND org_id = :org_id",
        FeedbackTargetType.answer: "SELECT left(answer_text, 80) FROM public.knowledge_answers WHERE id = :tid AND org_id = :org_id",
        FeedbackTargetType.contradiction: "SELECT left(description, 80) FROM public.contradictions WHERE id = :tid AND org_id = :org_id",
        FeedbackTargetType.citation: "SELECT left(excerpt, 80) FROM public.evidence_spans WHERE id = :tid AND org_id = :org_id",
        FeedbackTargetType.interview: "SELECT title FROM public.gap_interviews WHERE id = :tid AND org_id = :org_id",
    }
    label = db.execute(text(queries[target_type]), {"tid": str(target_id), "org_id": str(org_id)}).scalar()
    if label is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feedback target {target_type.value} not found in this organization.",
        )
    return str(label)


def _derive_workflow_state(
    db: Session, org_id: UUID, feedback_id: UUID
) -> tuple[FeedbackStatus, Optional[UUID], Optional[str], bool, Optional[str], Optional[str], List[FeedbackAuditItem]]:
    rows = (
        db.execute(
            text(
                """
                SELECT a.action, p.email AS actor_email, a.metadata, a.created_at
                FROM public.audit_logs a
                LEFT JOIN public.profiles p ON p.id = a.actor_id
                WHERE a.org_id = :org_id
                  AND a.entity_id = :fid
                  AND a.action LIKE 'feedback_%'
                ORDER BY a.created_at ASC
                """
            ),
            {"org_id": str(org_id), "fid": str(feedback_id)},
        )
        .mappings()
        .all()
    )

    cur_status = FeedbackStatus.pending
    assigned_to: Optional[UUID] = None
    assigned_email: Optional[str] = None
    is_fp = False
    prop_val: Optional[str] = None
    prop_unit: Optional[str] = None
    history: List[FeedbackAuditItem] = []

    for r in rows:
        meta = r["metadata"] or {}
        if meta.get("status") in FeedbackStatus._value2member_map_:
            cur_status = FeedbackStatus(meta["status"])
        if meta.get("assigned_to"):
            assigned_to = UUID(str(meta["assigned_to"]))
            assigned_email = meta.get("assigned_to_email")
        if meta.get("is_false_positive"):
            is_fp = True
        if meta.get("proposed_value") is not None:
            prop_val = meta["proposed_value"]
        if meta.get("proposed_unit") is not None:
            prop_unit = meta["proposed_unit"]
        history.append(FeedbackAuditItem(**r))

    history.reverse()
    return cur_status, assigned_to, assigned_email, is_fp, prop_val, prop_unit, history


def _build_item(db: Session, org_id: UUID, row: dict) -> FeedbackItemResponse:
    st, assigned_to, assigned_email, is_fp, prop_val, prop_unit, history = _derive_workflow_state(
        db, org_id, row["id"]
    )
    target_type = FeedbackTargetType(row["target_type"])
    try:
        label = _validate_target(db, org_id, target_type, row["target_id"])
    except HTTPException:
        label = str(row["target_id"])

    return FeedbackItemResponse(
        id=row["id"],
        org_id=row["org_id"],
        target_type=target_type,
        target_id=row["target_id"],
        target_label=label,
        status=st,
        rating=row["rating"],
        is_helpful=row["is_helpful"],
        is_false_positive=is_fp,
        correction_text=row["correction_text"],
        proposed_value=prop_val,
        proposed_unit=prop_unit,
        comment=row["comment"],
        created_by=row["created_by"],
        created_by_email=row["created_by_email"],
        assigned_to=assigned_to,
        assigned_to_email=assigned_email,
        created_at=row["created_at"],
        history=history,
    )


def list_feedback(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    status_filter: Optional[str] = None,
    target_type: Optional[str] = None,
    search: Optional[str] = None,
) -> List[FeedbackItemResponse]:
    get_organization(db, user, org_id)
    query = """
        SELECT f.id, f.org_id, f.target_type, f.target_id, f.rating,
               f.is_helpful, f.correction_text, f.comment, f.created_by,
               p.email AS created_by_email, f.created_at
        FROM public.feedback_events f
        LEFT JOIN public.profiles p ON p.id = f.created_by
        WHERE f.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if target_type:
        query += " AND f.target_type = CAST(:tt AS public.feedback_target_type)"
        params["tt"] = target_type
    if search and search.strip():
        query += " AND (f.comment ILIKE :s OR f.correction_text ILIKE :s)"
        params["s"] = f"%{search.strip()}%"
    query += " ORDER BY f.created_at DESC"

    rows = db.execute(text(query), params).mappings().all()
    items = [_build_item(db, org_id, dict(r)) for r in rows]
    if status_filter:
        items = [i for i in items if i.status.value == status_filter]
    return items


def create_feedback(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: FeedbackCreateRequest
) -> FeedbackItemResponse:
    get_organization(db, user, org_id)
    _require_reviewer_plus(db, org_id)
    ensure_profile(db, user)

    if (
        payload.rating is None
        and payload.is_helpful is None
        and not payload.correction_text
        and not payload.comment
        and not payload.reason
    ):
        raise HTTPException(
            status_code=422,
            detail="Provide at least a rating, helpfulness flag, correction, or comment.",
        )

    _validate_target(db, org_id, payload.target_type, payload.target_id)

    # Prevent duplicate pending feedback from the same user on the same target
    existing_ids = db.execute(
        text(
            """
            SELECT id FROM public.feedback_events
            WHERE org_id = :org_id
              AND target_type = CAST(:tt AS public.feedback_target_type)
              AND target_id = :tid
              AND created_by = :uid
            """
        ),
        {
            "org_id": str(org_id),
            "tt": payload.target_type.value,
            "tid": str(payload.target_id),
            "uid": str(user.id),
        },
    ).scalars().all()

    for eid in existing_ids:
        st, *_ = _derive_workflow_state(db, org_id, eid)
        if st in (FeedbackStatus.pending, FeedbackStatus.assigned):
            raise HTTPException(
                status_code=409,
                detail="You already have an active pending feedback item on this target.",
            )

    fid = uuid4()
    combined_comment = payload.comment or payload.reason
    is_helpful = False if payload.is_false_positive and payload.is_helpful is None else payload.is_helpful

    db.execute(
        text(
            """
            INSERT INTO public.feedback_events (
                id, org_id, target_type, target_id, rating, is_helpful,
                correction_text, comment, created_by
            )
            VALUES (
                :id, :org_id, CAST(:tt AS public.feedback_target_type), :tid,
                :rating, :helpful, :corr, :comment, :uid
            )
            """
        ),
        {
            "id": str(fid),
            "org_id": str(org_id),
            "tt": payload.target_type.value,
            "tid": str(payload.target_id),
            "rating": payload.rating,
            "helpful": is_helpful,
            "corr": payload.correction_text.strip() if payload.correction_text else None,
            "comment": combined_comment.strip() if combined_comment else None,
            "uid": str(user.id),
        },
    )

    initial_status = FeedbackStatus.corrected.value if payload.correction_text else FeedbackStatus.pending.value
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:org_id, :actor_id, 'feedback_created', 'other', :fid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "fid": str(fid),
            "meta": json.dumps(
                {
                    "status": initial_status,
                    "target_type": payload.target_type.value,
                    "target_id": str(payload.target_id),
                    "is_false_positive": payload.is_false_positive,
                    "reason": payload.reason,
                    "proposed_value": payload.proposed_value,
                    "proposed_unit": payload.proposed_unit,
                }
            ),
        },
    )
    items = list_feedback(db, user, org_id)
    return next(i for i in items if i.id == fid)


def assign_feedback(
    db: Session, user: AuthenticatedUser, org_id: UUID, feedback_id: UUID, payload: FeedbackAssignRequest
) -> FeedbackItemResponse:
    get_organization(db, user, org_id)
    _require_reviewer_plus(db, org_id)
    ensure_profile(db, user)

    exists = db.execute(
        text("SELECT 1 FROM public.feedback_events WHERE id = :fid AND org_id = :org_id"),
        {"fid": str(feedback_id), "org_id": str(org_id)},
    ).scalar()
    if not exists:
        raise HTTPException(status_code=404, detail="Feedback item not found.")

    cur_status, *_ = _derive_workflow_state(db, org_id, feedback_id)
    if cur_status in (FeedbackStatus.approved, FeedbackStatus.dismissed):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot assign feedback with terminal status '{cur_status.value}'.",
        )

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

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:org_id, :actor_id, 'feedback_assigned', 'other', :fid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "fid": str(feedback_id),
            "meta": json.dumps(
                {
                    "status": FeedbackStatus.assigned.value,
                    "assigned_to": str(payload.assignee_user_id),
                    "assigned_to_email": assignee_email,
                    "notes": payload.notes,
                }
            ),
        },
    )
    items = list_feedback(db, user, org_id)
    return next(i for i in items if i.id == feedback_id)


def review_feedback(
    db: Session, user: AuthenticatedUser, org_id: UUID, feedback_id: UUID, payload: FeedbackReviewRequest
) -> FeedbackItemResponse:
    get_organization(db, user, org_id)
    _require_reviewer_plus(db, org_id)
    ensure_profile(db, user)

    if payload.status == FeedbackStatus.approved:
        raise HTTPException(
            status_code=400,
            detail="Use /approve-correction with owner/admin role to approve a correction.",
        )
    if payload.status in (FeedbackStatus.pending, FeedbackStatus.assigned):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid review transition target '{payload.status.value}'.",
        )

    exists = db.execute(
        text("SELECT 1 FROM public.feedback_events WHERE id = :fid AND org_id = :org_id"),
        {"fid": str(feedback_id), "org_id": str(org_id)},
    ).scalar()
    if not exists:
        raise HTTPException(status_code=404, detail="Feedback item not found.")

    cur_status, *_ = _derive_workflow_state(db, org_id, feedback_id)
    if cur_status in (FeedbackStatus.approved, FeedbackStatus.dismissed):
        raise HTTPException(
            status_code=400,
            detail=f"Cannot transition feedback from terminal status '{cur_status.value}'.",
        )

    if payload.correction_text and db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        db.execute(
            text("UPDATE public.feedback_events SET correction_text = :c WHERE id = :fid"),
            {"c": payload.correction_text.strip(), "fid": str(feedback_id)},
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:org_id, :actor_id, 'feedback_reviewed', 'other', :fid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "fid": str(feedback_id),
            "meta": json.dumps(
                {
                    "status": payload.status.value,
                    "notes": payload.notes,
                    "correction_text": payload.correction_text,
                    "proposed_value": payload.proposed_value,
                    "proposed_unit": payload.proposed_unit,
                }
            ),
        },
    )
    items = list_feedback(db, user, org_id)
    return next(i for i in items if i.id == feedback_id)


def approve_correction(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    feedback_id: UUID,
    payload: FeedbackApproveCorrectionRequest,
) -> FeedbackItemResponse:
    """Apply a human-submitted claim correction as a new claim_version only after owner/admin approval."""
    get_organization(db, user, org_id)
    _require_approver(db, org_id)
    ensure_profile(db, user)

    items = list_feedback(db, user, org_id)
    item = next((i for i in items if i.id == feedback_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Feedback item not found.")
    if item.status == FeedbackStatus.approved:
        raise HTTPException(status_code=400, detail="Correction has already been approved.")
    if item.status == FeedbackStatus.dismissed:
        raise HTTPException(status_code=400, detail="Cannot approve a dismissed feedback item.")
    if not item.correction_text and not item.proposed_value:
        raise HTTPException(status_code=400, detail="Feedback item has no correction to apply.")

    if item.target_type == FeedbackTargetType.claim:
        cur = claim_service.get_claim_detail(db, user, org_id, item.target_id)
        cv = cur.current_version
        new_stmt = item.correction_text or cur.statement or ""
        claim_service.create_claim_version(
            db,
            user,
            org_id,
            item.target_id,
            ClaimVersionCreateRequest(
                statement=new_stmt,
                claim_kind=cv.claim_kind if cv else ClaimKind.policy,
                confidence=cv.confidence if cv else 0.9,
                subject=cv.subject if cv else None,
                predicate=cv.predicate if cv else None,
                value=item.proposed_value or (cv.value if cv else None),
                unit=item.proposed_unit or (cv.unit if cv else None),
                condition_scope=cv.condition_scope if cv else None,
            ),
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:org_id, :actor_id, 'feedback_correction_approved', 'other', :fid, CAST(:meta AS jsonb), clock_timestamp())"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "fid": str(feedback_id),
            "meta": json.dumps({"status": FeedbackStatus.approved.value, "notes": payload.notes}),
        },
    )
    updated_items = list_feedback(db, user, org_id)
    return next(i for i in updated_items if i.id == feedback_id)


def get_feedback_analytics(
    db: Session, user: AuthenticatedUser, org_id: UUID
) -> FeedbackAnalyticsResponse:
    items = list_feedback(db, user, org_id)
    counts: Dict[str, int] = {s.value: 0 for s in FeedbackStatus}
    by_target: Dict[str, int] = {}
    fp_count = 0

    for i in items:
        counts[i.status.value] = counts.get(i.status.value, 0) + 1
        by_target[i.target_type.value] = by_target.get(i.target_type.value, 0) + 1
        if i.is_false_positive:
            fp_count += 1

    recs: List[LearningRecommendation] = []
    if fp_count >= 1 and by_target.get("contradiction", 0) >= 1:
        recs.append(
            LearningRecommendation(
                area="Contradiction Court Thresholds",
                signal=f"{fp_count} negative/false-positive feedback item(s) recorded.",
                recommendation="Raise semantic similarity threshold or tighten scope-exclusion prompts before flagging LLM-based contradictions.",
            )
        )
    if counts.get("corrected", 0) + counts.get("approved", 0) >= 1:
        recs.append(
            LearningRecommendation(
                area="Claim Extraction & Normalization",
                signal=f"{counts['corrected'] + counts['approved']} human correction(s) submitted.",
                recommendation="Review corrected claim predicates/units and add normalization rules for recurring domain terms.",
            )
        )
    if by_target.get("answer", 0) >= 1 and fp_count >= 1:
        recs.append(
            LearningRecommendation(
                area="Answer Retrieval & Grounding",
                signal="Negative feedback detected on Knowledge Answers.",
                recommendation="Increase retrieval top-k or prioritize verified/active claims over unverified drafts.",
            )
        )

    return FeedbackAnalyticsResponse(
        total_feedback=len(items),
        pending_count=counts["pending"] + counts["assigned"],
        accepted_count=counts["accepted"],
        dismissed_count=counts["dismissed"],
        corrected_count=counts["corrected"],
        approved_count=counts["approved"],
        false_positive_count=fp_count,
        by_target_type=by_target,
        recommendations=recs,
    )
