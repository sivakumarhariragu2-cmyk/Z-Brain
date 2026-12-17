import hashlib
import json
from typing import List, Tuple
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.evidence import (
    EvidenceIntegrityItem,
    EvidenceIntegrityReport,
    IntegrityHistoryItem,
    IntegrityStatus,
    ReverifyRequest,
)
from app.services.orgs import ensure_profile, get_organization


def _sha256(text_val: str) -> str:
    return hashlib.sha256(text_val.encode("utf-8")).hexdigest()


def _evaluate_span(row: dict) -> Tuple[IntegrityStatus, bool, str]:
    """Actively verify an evidence span against stored document text, checksums, and locators."""
    doc_status = row["doc_status"]
    extracted = row["extracted_text"]
    c_start = int(row["char_start"])
    c_end = int(row["char_end"])
    excerpt = row["excerpt"]
    excerpt_sha = row["excerpt_sha256"]
    locator = row["locator"]
    chunk_page = row["chunk_page"]
    is_current_dv = bool(row["document_version_id"] == row["current_version_id"])

    if doc_status in ("failed", "archived") or extracted is None:
        return (
            IntegrityStatus.missing,
            False,
            f"Source document is {doc_status} or extracted text is missing.",
        )

    if row["dv_sha256"] != row["doc_sha256"] and is_current_dv:
        return (
            IntegrityStatus.failed,
            False,
            "Document SHA-256 checksum mismatch against current version.",
        )

    if c_start < 0 or c_end <= c_start or c_end > len(extracted):
        return (
            IntegrityStatus.failed,
            False,
            f"Invalid character offset [{c_start}:{c_end}] for document length {len(extracted)}.",
        )

    actual_slice = extracted[c_start:c_end]
    if actual_slice != excerpt:
        return (
            IntegrityStatus.failed,
            False,
            "Source document text at span no longer matches cited excerpt (document modified).",
        )

    if _sha256(excerpt) != excerpt_sha:
        return (
            IntegrityStatus.failed,
            False,
            "Excerpt SHA-256 checksum mismatch.",
        )

    if locator and locator.startswith("page:") and chunk_page is not None:
        try:
            expected_page = int(locator.split(":", 1)[1])
            if expected_page != int(chunk_page):
                return (
                    IntegrityStatus.needs_reverification,
                    False,
                    f"Page reference mismatch: locator says page {expected_page}, chunk is page {chunk_page}.",
                )
        except ValueError:
            return (
                IntegrityStatus.needs_reverification,
                False,
                f"Malformed page locator '{locator}'.",
            )

    if not is_current_dv:
        return (
            IntegrityStatus.needs_reverification,
            True,
            f"Valid against historical v{row['version_number']}, but a newer document version is active.",
        )

    return IntegrityStatus.verified, True, "Checksum and character-offset span verified."


def get_integrity_report(
    db: Session, user: AuthenticatedUser, org_id: UUID
) -> EvidenceIntegrityReport:
    get_organization(db, user, org_id)

    rows = (
        db.execute(
            text(
                """
                SELECT es.id AS span_id, c.id AS claim_id, c.claim_key,
                       es.claim_version_id, d.id AS document_id, d.title AS document_title,
                       d.status AS doc_status, d.content_sha256 AS doc_sha256,
                       d.current_version_id,
                       dv.id AS document_version_id, dv.version_number,
                       dv.content_sha256 AS dv_sha256, dv.extracted_text,
                       es.char_start, es.char_end, es.excerpt, es.excerpt_sha256,
                       es.locator, es.integrity_ok AS stored_integrity_ok,
                       dc.page_number AS chunk_page
                FROM public.evidence_spans es
                JOIN public.claim_versions cv ON cv.id = es.claim_version_id
                JOIN public.claims c ON c.id = cv.claim_id
                JOIN public.document_versions dv ON dv.id = es.document_version_id
                JOIN public.documents d ON d.id = dv.document_id
                LEFT JOIN public.document_chunks dc ON dc.id = es.chunk_id
                WHERE es.org_id = :org_id
                ORDER BY es.created_at DESC
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    items: List[EvidenceIntegrityItem] = []
    counts = {
        IntegrityStatus.verified: 0,
        IntegrityStatus.failed: 0,
        IntegrityStatus.missing: 0,
        IntegrityStatus.needs_reverification: 0,
    }

    for r in rows:
        st, ok, reason = _evaluate_span(dict(r))
        counts[st] += 1
        items.append(
            EvidenceIntegrityItem(
                span_id=r["span_id"],
                claim_id=r["claim_id"],
                claim_key=r["claim_key"],
                claim_version_id=r["claim_version_id"],
                document_id=r["document_id"],
                document_title=r["document_title"],
                document_version_id=r["document_version_id"],
                version_number=r["version_number"],
                is_current_document_version=(r["document_version_id"] == r["current_version_id"]),
                char_start=r["char_start"],
                char_end=r["char_end"],
                excerpt=r["excerpt"],
                excerpt_sha256=r["excerpt_sha256"],
                locator=r["locator"],
                stored_integrity_ok=r["stored_integrity_ok"],
                computed_integrity_ok=ok,
                status=st,
                reason=reason,
            )
        )

    hist_rows = (
        db.execute(
            text(
                """
                SELECT a.id, a.action, p.email AS actor_email, a.metadata, a.created_at
                FROM public.audit_logs a
                LEFT JOIN public.profiles p ON p.id = a.actor_id
                WHERE a.org_id = :org_id
                  AND a.action IN ('evidence_integrity_checked', 'evidence_reverified')
                ORDER BY a.created_at DESC
                LIMIT 30
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    return EvidenceIntegrityReport(
        total_spans=len(items),
        verified_count=counts[IntegrityStatus.verified],
        failed_count=counts[IntegrityStatus.failed],
        missing_count=counts[IntegrityStatus.missing],
        needs_reverification_count=counts[IntegrityStatus.needs_reverification],
        items=items,
        history=[IntegrityHistoryItem(**h) for h in hist_rows],
    )


def verify_and_record_integrity(
    db: Session, user: AuthenticatedUser, org_id: UUID
) -> EvidenceIntegrityReport:
    get_organization(db, user, org_id)
    can_check = db.execute(
        text("SELECT public.has_org_role(:org_id, 'reviewer', 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not can_check:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Viewers cannot run integrity checks.")
    ensure_profile(db, user)

    report = get_integrity_report(db, user, org_id)

    can_update = db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if can_update:
        for item in report.items:
            if item.stored_integrity_ok != item.computed_integrity_ok:
                db.execute(
                    text("UPDATE public.evidence_spans SET integrity_ok = :ok WHERE id = :id AND org_id = :org_id"),
                    {"ok": item.computed_integrity_ok, "id": str(item.span_id), "org_id": str(org_id)},
                )
                item.stored_integrity_ok = item.computed_integrity_ok

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, metadata) "
            "VALUES (:org_id, :actor_id, 'evidence_integrity_checked', 'other', CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "meta": json.dumps(
                {
                    "total_spans": report.total_spans,
                    "verified": report.verified_count,
                    "failed": report.failed_count,
                    "missing": report.missing_count,
                    "needs_reverification": report.needs_reverification_count,
                }
            ),
        },
    )
    return get_integrity_report(db, user, org_id)


def reverify_span(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    span_id: UUID,
    payload: ReverifyRequest,
) -> EvidenceIntegrityItem:
    get_organization(db, user, org_id)
    if not db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only editors, admins, or owners can reverify or realign evidence spans.",
        )
    ensure_profile(db, user)

    report = get_integrity_report(db, user, org_id)
    item = next((i for i in report.items if i.span_id == span_id), None)
    if not item:
        raise HTTPException(status_code=404, detail="Evidence span not found.")

    if payload.realign_to_current:
        cur_doc = (
            db.execute(
                text(
                    """
                    SELECT d.current_version_id, dv.extracted_text
                    FROM public.documents d
                    JOIN public.document_versions dv ON dv.id = d.current_version_id
                    WHERE d.id = :did AND d.org_id = :org_id
                    """
                ),
                {"did": str(item.document_id), "org_id": str(org_id)},
            )
            .mappings()
            .first()
        )
        if not cur_doc or not cur_doc["extracted_text"]:
            raise HTTPException(status_code=422, detail="Current document version has no extracted text.")
        pos = cur_doc["extracted_text"].find(item.excerpt)
        if pos == -1:
            raise HTTPException(
                status_code=422,
                detail="Cited excerpt was not found in the current document version; cannot auto-realign.",
            )
        db.execute(
            text(
                """
                UPDATE public.evidence_spans
                SET document_version_id = :dv_id,
                    char_start = :cs,
                    char_end = :ce
                WHERE id = :sid AND org_id = :org_id
                """
            ),
            {
                "dv_id": str(cur_doc["current_version_id"]),
                "cs": pos,
                "ce": pos + len(item.excerpt),
                "sid": str(span_id),
                "org_id": str(org_id),
            },
        )
    else:
        db.execute(
            text("UPDATE public.evidence_spans SET integrity_ok = :ok WHERE id = :sid AND org_id = :org_id"),
            {"ok": item.computed_integrity_ok, "sid": str(span_id), "org_id": str(org_id)},
        )

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'evidence_reverified', 'claim_version', :cv_id, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "cv_id": str(item.claim_version_id),
            "meta": json.dumps({"span_id": str(span_id), "realign_to_current": payload.realign_to_current}),
        },
    )

    refreshed = get_integrity_report(db, user, org_id)
    return next(i for i in refreshed.items if i.span_id == span_id)
