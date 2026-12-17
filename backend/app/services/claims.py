import json
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.claims import (
    ClaimCreateRequest,
    ClaimDetailResponse,
    ClaimLifecycleEventResponse,
    ClaimLifecycleStatus,
    ClaimSummary,
    ClaimTransitionRequest,
    ClaimVersionCreateRequest,
    ClaimVersionResponse,
    EvidenceSpanResponse,
)
from app.services.claim_extraction import _next_claim_key
from app.services.normalization import normalize_predicate, normalize_text_field, normalize_value_and_unit
from app.services.orgs import ensure_profile, get_organization


def _require_editor(db: Session, org_id: UUID) -> None:
    allowed = db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only editors, admins, or owners can modify claims.",
        )


def _get_claim_summary(db: Session, org_id: UUID, claim_id: UUID) -> ClaimSummary:
    row = (
        db.execute(
            text(
                """
                SELECT c.id, c.org_id, c.claim_key, c.lifecycle_status, c.current_version_id,
                       cv.statement, cv.claim_kind, cv.confidence, cv.subject, cv.predicate,
                       cv.value, cv.unit, cv.condition_scope, cv.effective_date,
                       (SELECT count(*) FROM public.claim_versions v WHERE v.claim_id = c.id) AS version_count,
                       c.created_at, c.updated_at
                FROM public.claims c
                LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.id = :claim_id AND c.org_id = :org_id
                """
            ),
            {"claim_id": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")
    return ClaimSummary(**row)


def list_claims(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    search: Optional[str] = None,
    lifecycle_status: Optional[str] = None,
    claim_kind: Optional[str] = None,
    min_confidence: Optional[float] = None,
) -> List[ClaimSummary]:
    get_organization(db, user, org_id)
    query = """
        SELECT c.id, c.org_id, c.claim_key, c.lifecycle_status, c.current_version_id,
               cv.statement, cv.claim_kind, cv.confidence, cv.subject, cv.predicate,
               cv.value, cv.unit, cv.condition_scope, cv.effective_date,
               (SELECT count(*) FROM public.claim_versions v WHERE v.claim_id = c.id) AS version_count,
               c.created_at, c.updated_at
        FROM public.claims c
        LEFT JOIN public.claim_versions cv ON cv.id = c.current_version_id
        WHERE c.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if search and search.strip():
        query += " AND (cv.statement ILIKE :search OR c.claim_key ILIKE :search OR cv.subject ILIKE :search)"
        params["search"] = f"%{search.strip()}%"
    if lifecycle_status:
        query += " AND c.lifecycle_status = CAST(:status AS public.claim_lifecycle_status)"
        params["status"] = lifecycle_status
    if claim_kind:
        query += " AND cv.claim_kind = CAST(:kind AS public.claim_kind)"
        params["kind"] = claim_kind
    if min_confidence is not None:
        query += " AND cv.confidence >= :min_conf"
        params["min_conf"] = min_confidence

    query += " ORDER BY c.updated_at DESC"
    rows = db.execute(text(query), params).mappings().all()
    return [ClaimSummary(**r) for r in rows]


def get_claim_detail(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID
) -> ClaimDetailResponse:
    get_organization(db, user, org_id)
    summary = _get_claim_summary(db, org_id, claim_id)

    ver_rows = (
        db.execute(
            text(
                """
                SELECT id, claim_id, version_number, statement, claim_kind, confidence,
                       subject, predicate, value, unit, condition_scope, effective_date,
                       owner_id, valid_from, valid_until, supersedes_version_id,
                       created_by, created_at
                FROM public.claim_versions
                WHERE claim_id = :claim_id AND org_id = :org_id
                ORDER BY version_number DESC
                """
            ),
            {"claim_id": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    versions = [ClaimVersionResponse(**r) for r in ver_rows]
    current_version = next((v for v in versions if v.id == summary.current_version_id), None)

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
                WHERE es.org_id = :org_id
                  AND es.claim_version_id = ANY(
                      SELECT id FROM public.claim_versions WHERE claim_id = :claim_id
                  )
                ORDER BY es.created_at DESC
                """
            ),
            {"org_id": str(org_id), "claim_id": str(claim_id)},
        )
        .mappings()
        .all()
    )
    evidence_spans = [EvidenceSpanResponse(**r) for r in ev_rows]

    event_rows = (
        db.execute(
            text(
                """
                SELECT id, claim_id, from_status, to_status, reason, actor_id, occurred_at
                FROM public.claim_lifecycle_events
                WHERE claim_id = :claim_id AND org_id = :org_id
                ORDER BY occurred_at DESC
                """
            ),
            {"claim_id": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    lifecycle_events = [ClaimLifecycleEventResponse(**r) for r in event_rows]

    allowed_rows = db.execute(
        text(
            """
            SELECT to_status
            FROM public.claim_lifecycle_transitions
            WHERE from_status = CAST(:from_status AS public.claim_lifecycle_status)
            ORDER BY to_status
            """
        ),
        {"from_status": summary.lifecycle_status.value},
    ).scalars().all()
    allowed_transitions = [ClaimLifecycleStatus(s) for s in allowed_rows]

    return ClaimDetailResponse(
        **summary.model_dump(),
        current_version=current_version,
        versions=versions,
        evidence_spans=evidence_spans,
        lifecycle_events=lifecycle_events,
        allowed_transitions=allowed_transitions,
    )


def create_claim(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: ClaimCreateRequest
) -> ClaimDetailResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)

    dv_exists = db.execute(
        text("SELECT 1 FROM public.document_versions WHERE id = :dv_id AND org_id = :org_id"),
        {"dv_id": str(payload.document_version_id), "org_id": str(org_id)},
    ).scalar()
    if not dv_exists:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Source document version not found in this organization.",
        )

    claim_id = uuid4()
    cv_id = uuid4()
    claim_key = _next_claim_key(db, org_id, "CLM")
    subject = normalize_text_field(payload.subject, 500)
    predicate = normalize_predicate(payload.predicate)
    val, unit = normalize_value_and_unit(payload.value, payload.unit)
    scope = normalize_text_field(payload.condition_scope, 1000)

    db.execute(
        text(
            """
            INSERT INTO public.claims (id, org_id, claim_key, lifecycle_status, created_by)
            VALUES (:id, :org_id, :key, CAST(:status AS public.claim_lifecycle_status), :created_by)
            """
        ),
        {
            "id": str(claim_id),
            "org_id": str(org_id),
            "key": claim_key,
            "status": payload.lifecycle_status.value,
            "created_by": str(user.id),
        },
    )
    db.execute(
        text(
            """
            INSERT INTO public.claim_versions (
                id, org_id, claim_id, version_number, statement, claim_kind, confidence,
                subject, predicate, value, unit, condition_scope, effective_date, owner_id, created_by
            )
            VALUES (
                :id, :org_id, :claim_id, 1, :statement, CAST(:kind AS public.claim_kind), :confidence,
                :subject, :predicate, :value, :unit, :scope, :eff_date, :owner_id, :created_by
            )
            """
        ),
        {
            "id": str(cv_id),
            "org_id": str(org_id),
            "claim_id": str(claim_id),
            "statement": payload.statement.strip(),
            "kind": payload.claim_kind.value,
            "confidence": round(payload.confidence, 3),
            "subject": subject,
            "predicate": predicate,
            "value": val,
            "unit": unit,
            "scope": scope,
            "eff_date": payload.effective_date,
            "owner_id": str(payload.owner_id) if payload.owner_id else None,
            "created_by": str(user.id),
        },
    )
    db.execute(
        text("UPDATE public.claims SET current_version_id = :cv_id WHERE id = :claim_id"),
        {"cv_id": str(cv_id), "claim_id": str(claim_id)},
    )
    db.execute(
        text(
            """
            INSERT INTO public.evidence_spans (
                org_id, claim_version_id, document_version_id,
                char_start, char_end, excerpt, excerpt_sha256, locator
            )
            VALUES (
                :org_id, :cv_id, :dv_id,
                :c_start, :c_end, :excerpt, public.sha256_hex(:excerpt), :locator
            )
            """
        ),
        {
            "org_id": str(org_id),
            "cv_id": str(cv_id),
            "dv_id": str(payload.document_version_id),
            "c_start": payload.char_start,
            "c_end": payload.char_end,
            "excerpt": payload.excerpt,
            "locator": payload.locator,
        },
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'claim_created', 'claim', :claim_id, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "claim_id": str(claim_id),
            "meta": json.dumps({"claim_key": claim_key}),
        },
    )
    return get_claim_detail(db, user, org_id, claim_id)


def create_claim_version(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    claim_id: UUID,
    payload: ClaimVersionCreateRequest,
) -> ClaimDetailResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)
    summary = _get_claim_summary(db, org_id, claim_id)

    prev_ver_id = summary.current_version_id
    next_ver_num = (
        db.execute(
            text("SELECT COALESCE(MAX(version_number), 0) + 1 FROM public.claim_versions WHERE claim_id = :cid"),
            {"cid": str(claim_id)},
        ).scalar()
        or 1
    )

    if prev_ver_id:
        db.execute(
            text(
                """
                UPDATE public.claim_versions
                SET valid_until = GREATEST(clock_timestamp(), valid_from + interval '1 microsecond')
                WHERE id = :prev_id AND valid_until IS NULL
                """
            ),
            {"prev_id": str(prev_ver_id)},
        )

    cv_id = uuid4()
    subject = normalize_text_field(payload.subject, 500)
    predicate = normalize_predicate(payload.predicate)
    val, unit = normalize_value_and_unit(payload.value, payload.unit)
    scope = normalize_text_field(payload.condition_scope, 1000)

    db.execute(
        text(
            """
            INSERT INTO public.claim_versions (
                id, org_id, claim_id, version_number, statement, claim_kind, confidence,
                subject, predicate, value, unit, condition_scope, effective_date,
                owner_id, supersedes_version_id, valid_from, created_by
            )
            VALUES (
                :id, :org_id, :claim_id, :ver_num, :statement, CAST(:kind AS public.claim_kind), :confidence,
                :subject, :predicate, :value, :unit, :scope, :eff_date,
                :owner_id, :supersedes_id,
                COALESCE((SELECT valid_until FROM public.claim_versions WHERE id = :supersedes_id), clock_timestamp()),
                :created_by
            )
            """
        ),
        {
            "id": str(cv_id),
            "org_id": str(org_id),
            "claim_id": str(claim_id),
            "ver_num": next_ver_num,
            "statement": payload.statement.strip(),
            "kind": payload.claim_kind.value,
            "confidence": round(payload.confidence, 3),
            "subject": subject,
            "predicate": predicate,
            "value": val,
            "unit": unit,
            "scope": scope,
            "eff_date": payload.effective_date,
            "owner_id": str(payload.owner_id) if payload.owner_id else None,
            "supersedes_id": str(prev_ver_id) if prev_ver_id else None,
            "created_by": str(user.id),
        },
    )
    db.execute(
        text("UPDATE public.claims SET current_version_id = :cv_id WHERE id = :claim_id"),
        {"cv_id": str(cv_id), "claim_id": str(claim_id)},
    )

    if payload.document_version_id and payload.excerpt and payload.char_start is not None and payload.char_end is not None:
        db.execute(
            text(
                """
                INSERT INTO public.evidence_spans (
                    org_id, claim_version_id, document_version_id,
                    char_start, char_end, excerpt, excerpt_sha256, locator
                )
                VALUES (
                    :org_id, :cv_id, :dv_id,
                    :c_start, :c_end, :excerpt, public.sha256_hex(:excerpt), :locator
                )
                """
            ),
            {
                "org_id": str(org_id),
                "cv_id": str(cv_id),
                "dv_id": str(payload.document_version_id),
                "c_start": payload.char_start,
                "c_end": payload.char_end,
                "excerpt": payload.excerpt,
                "locator": payload.locator,
            },
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'claim_version_created', 'claim_version', :cv_id, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "cv_id": str(cv_id),
            "meta": json.dumps({"claim_id": str(claim_id), "version_number": next_ver_num}),
        },
    )
    return get_claim_detail(db, user, org_id, claim_id)


def transition_claim_lifecycle(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    claim_id: UUID,
    payload: ClaimTransitionRequest,
) -> ClaimDetailResponse:
    get_organization(db, user, org_id)
    _require_editor(db, org_id)
    ensure_profile(db, user)
    summary = _get_claim_summary(db, org_id, claim_id)

    try:
        with db.begin_nested():
            db.execute(
                text(
                    """
                    UPDATE public.claims
                    SET lifecycle_status = CAST(:to_status AS public.claim_lifecycle_status)
                    WHERE id = :claim_id AND org_id = :org_id
                    """
                ),
                {
                    "to_status": payload.to_status.value,
                    "claim_id": str(claim_id),
                    "org_id": str(org_id),
                },
            )
    except DBAPIError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Illegal claim lifecycle transition: {summary.lifecycle_status.value} -> {payload.to_status.value}",
        ) from exc

    if payload.reason:
        db.execute(
            text(
                """
                UPDATE public.claim_lifecycle_events
                SET reason = :reason
                WHERE id = (
                    SELECT id FROM public.claim_lifecycle_events
                    WHERE claim_id = :claim_id AND to_status = CAST(:to_status AS public.claim_lifecycle_status)
                    ORDER BY occurred_at DESC
                    LIMIT 1
                )
                """
            ),
            {
                "reason": payload.reason.strip(),
                "claim_id": str(claim_id),
                "to_status": payload.to_status.value,
            },
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'claim_lifecycle_transitioned', 'claim', :claim_id, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "claim_id": str(claim_id),
            "meta": json.dumps(
                {
                    "from": summary.lifecycle_status.value,
                    "to": payload.to_status.value,
                    "reason": payload.reason,
                }
            ),
        },
    )
    return get_claim_detail(db, user, org_id, claim_id)
