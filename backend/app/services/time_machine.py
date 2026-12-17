from datetime import datetime
from typing import Dict, List
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.answers import AskQuestionRequest, KnowledgeAnswerResponse
from app.schemas.time_machine import (
    ClaimDiffItem,
    ClaimHistoryResponse,
    ClaimHistoryVersionItem,
    DocumentHistoryResponse,
    DocumentHistoryVersionItem,
    HistoricalAskRequest,
    HistoricalClaimItem,
    HistoricalDocumentItem,
    TimeMachineCompareResponse,
    TimeMachineSnapshotResponse,
)
from app.services import answers as answer_service
from app.services.orgs import get_organization


def _historical_status_as_of(db: Session, claim_id: UUID, current_status: str, as_of: datetime) -> str:
    """Resolve the claim's lifecycle status as of `as_of` without leaking future transitions."""
    last_ev = db.execute(
        text(
            """
            SELECT to_status
            FROM public.claim_lifecycle_events
            WHERE claim_id = :cid AND occurred_at <= :as_of
            ORDER BY occurred_at DESC
            LIMIT 1
            """
        ),
        {"cid": str(claim_id), "as_of": as_of},
    ).scalar()
    if last_ev:
        return last_ev

    # If no events <= as_of, check if an event occurred AFTER as_of; its from_status was the status at as_of.
    first_future = db.execute(
        text(
            """
            SELECT from_status
            FROM public.claim_lifecycle_events
            WHERE claim_id = :cid AND occurred_at > :as_of
            ORDER BY occurred_at ASC
            LIMIT 1
            """
        ),
        {"cid": str(claim_id), "as_of": as_of},
    ).scalar()
    if first_future:
        return first_future
    return current_status


def get_snapshot(
    db: Session, user: AuthenticatedUser, org_id: UUID, as_of: datetime
) -> TimeMachineSnapshotResponse:
    get_organization(db, user, org_id)

    claim_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT ON (c.id)
                       c.id AS claim_id, c.claim_key, c.lifecycle_status AS current_status,
                       c.created_at AS discovered_at,
                       cv.id AS claim_version_id, cv.version_number, cv.statement,
                       cv.claim_kind, cv.confidence, cv.subject, cv.predicate,
                       cv.value, cv.unit, cv.condition_scope, cv.effective_date,
                       cv.created_at AS version_created_at, cv.valid_from, cv.valid_until,
                       dv.created_at AS uploaded_at, dv.document_id,
                       doc.title AS document_title, es.excerpt AS evidence_excerpt
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.claim_id = c.id
                LEFT JOIN public.evidence_spans es ON es.claim_version_id = cv.id
                LEFT JOIN public.document_versions dv ON dv.id = es.document_version_id AND dv.created_at <= :as_of
                LEFT JOIN public.documents doc ON doc.id = dv.document_id
                WHERE c.org_id = :org_id
                  AND c.created_at <= :as_of
                  AND cv.valid_from <= :as_of
                  AND (cv.valid_until IS NULL OR cv.valid_until > :as_of)
                ORDER BY c.id, cv.version_number DESC, es.created_at ASC
                """
            ),
            {"org_id": str(org_id), "as_of": as_of},
        )
        .mappings()
        .all()
    )

    claims_out: List[HistoricalClaimItem] = []
    changed_after = 0
    for r in claim_rows:
        hist_status = _historical_status_as_of(db, r["claim_id"], r["current_status"], as_of)
        later_exists = bool(
            db.execute(
                text(
                    """
                    SELECT 1 FROM public.claim_versions
                    WHERE claim_id = :cid AND valid_from > :as_of
                    LIMIT 1
                    """
                ),
                {"cid": str(r["claim_id"]), "as_of": as_of},
            ).scalar()
            or hist_status != r["current_status"]
        )
        if later_exists:
            changed_after += 1

        claims_out.append(
            HistoricalClaimItem(
                claim_id=r["claim_id"],
                claim_key=r["claim_key"],
                claim_version_id=r["claim_version_id"],
                version_number=r["version_number"],
                statement=r["statement"],
                claim_kind=r["claim_kind"],
                historical_status=hist_status,
                confidence=float(r["confidence"]),
                subject=r["subject"],
                predicate=r["predicate"],
                value=r["value"],
                unit=r["unit"],
                condition_scope=r["condition_scope"],
                effective_date=r["effective_date"],
                uploaded_at=r["uploaded_at"],
                discovered_at=r["discovered_at"],
                version_created_at=r["version_created_at"],
                valid_from=r["valid_from"],
                valid_until=r["valid_until"],
                document_id=r["document_id"],
                document_title=r["document_title"],
                evidence_excerpt=r["evidence_excerpt"],
                changed_after_as_of=later_exists,
            )
        )

    doc_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT ON (d.id)
                       d.id AS document_id, dv.id AS document_version_id, d.title,
                       dv.version_number, d.source_type, dv.content_sha256,
                       dv.created_at AS uploaded_at, dv.valid_from, dv.valid_until
                FROM public.documents d
                JOIN public.document_versions dv ON dv.document_id = d.id
                WHERE d.org_id = :org_id
                  AND dv.created_at <= :as_of
                  AND dv.valid_from <= :as_of
                  AND (dv.valid_until IS NULL OR dv.valid_until > :as_of)
                ORDER BY d.id, dv.version_number DESC
                """
            ),
            {"org_id": str(org_id), "as_of": as_of},
        )
        .mappings()
        .all()
    )
    docs_out = [HistoricalDocumentItem(**d) for d in doc_rows]

    return TimeMachineSnapshotResponse(
        as_of=as_of,
        claim_count=len(claims_out),
        document_count=len(docs_out),
        changed_after_count=changed_after,
        claims=claims_out,
        documents=docs_out,
    )


def get_claim_history(
    db: Session, user: AuthenticatedUser, org_id: UUID, claim_id: UUID
) -> ClaimHistoryResponse:
    get_organization(db, user, org_id)
    c = (
        db.execute(
            text(
                "SELECT id, claim_key, lifecycle_status, created_at FROM public.claims "
                "WHERE id = :cid AND org_id = :org_id"
            ),
            {"cid": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not c:
        raise HTTPException(status_code=404, detail="Claim not found.")

    ver_rows = (
        db.execute(
            text(
                """
                SELECT DISTINCT ON (cv.version_number)
                       cv.id AS claim_version_id, cv.version_number, cv.statement,
                       cv.claim_kind, cv.confidence, cv.value, cv.unit,
                       cv.condition_scope, cv.effective_date,
                       cv.created_at AS version_created_at, cv.valid_from, cv.valid_until,
                       dv.created_at AS uploaded_at, doc.title AS document_title,
                       es.excerpt AS evidence_excerpt
                FROM public.claim_versions cv
                LEFT JOIN public.evidence_spans es ON es.claim_version_id = cv.id
                LEFT JOIN public.document_versions dv ON dv.id = es.document_version_id
                LEFT JOIN public.documents doc ON doc.id = dv.document_id
                WHERE cv.claim_id = :cid AND cv.org_id = :org_id
                ORDER BY cv.version_number DESC, es.created_at ASC
                """
            ),
            {"cid": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    events = (
        db.execute(
            text(
                """
                SELECT from_status, to_status, reason, occurred_at
                FROM public.claim_lifecycle_events
                WHERE claim_id = :cid AND org_id = :org_id
                ORDER BY occurred_at DESC
                """
            ),
            {"cid": str(claim_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    return ClaimHistoryResponse(
        claim_id=c["id"],
        claim_key=c["claim_key"],
        current_status=c["lifecycle_status"],
        discovered_at=c["created_at"],
        versions=[
            ClaimHistoryVersionItem(**v, discovered_at=c["created_at"])
            for v in ver_rows
        ],
        lifecycle_events=[dict(e) for e in events],
    )


def get_document_history(
    db: Session, user: AuthenticatedUser, org_id: UUID, document_id: UUID
) -> DocumentHistoryResponse:
    get_organization(db, user, org_id)
    d = (
        db.execute(
            text(
                "SELECT id, title, source_type, status FROM public.documents "
                "WHERE id = :did AND org_id = :org_id"
            ),
            {"did": str(document_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not d:
        raise HTTPException(status_code=404, detail="Document not found.")

    vers = (
        db.execute(
            text(
                """
                SELECT dv.id AS document_version_id, dv.version_number, dv.content_sha256,
                       dv.mime_type, dv.byte_size, dv.created_at AS uploaded_at,
                       dv.valid_from, dv.valid_until,
                       (SELECT count(*) FROM public.document_chunks dc WHERE dc.document_version_id = dv.id) AS chunk_count
                FROM public.document_versions dv
                WHERE dv.document_id = :did AND dv.org_id = :org_id
                ORDER BY dv.version_number DESC
                """
            ),
            {"did": str(document_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    return DocumentHistoryResponse(
        document_id=d["id"],
        title=d["title"],
        source_type=d["source_type"],
        current_status=d["status"],
        versions=[DocumentHistoryVersionItem(**v) for v in vers],
    )


def compare_snapshots(
    db: Session, user: AuthenticatedUser, org_id: UUID, from_ts: datetime, to_ts: datetime
) -> TimeMachineCompareResponse:
    if to_ts < from_ts:
        raise HTTPException(status_code=400, detail="'to' timestamp must be >= 'from' timestamp.")

    snap_from = get_snapshot(db, user, org_id, from_ts)
    snap_to = get_snapshot(db, user, org_id, to_ts)

    from_map: Dict[UUID, HistoricalClaimItem] = {c.claim_id: c for c in snap_from.claims}
    to_map: Dict[UUID, HistoricalClaimItem] = {c.claim_id: c for c in snap_to.claims}

    added: List[ClaimDiffItem] = []
    modified: List[ClaimDiffItem] = []
    retired_or_expired: List[ClaimDiffItem] = []

    for cid, c_to in to_map.items():
        if cid not in from_map:
            added.append(
                ClaimDiffItem(
                    claim_id=cid,
                    claim_key=c_to.claim_key,
                    change_type="added",
                    to_statement=c_to.statement,
                    to_status=c_to.historical_status,
                    to_version_number=c_to.version_number,
                )
            )
        else:
            c_from = from_map[cid]
            if (
                c_from.historical_status not in ("retired", "superseded", "expired")
                and c_to.historical_status in ("retired", "superseded", "expired")
            ):
                retired_or_expired.append(
                    ClaimDiffItem(
                        claim_id=cid,
                        claim_key=c_to.claim_key,
                        change_type="retired_or_expired",
                        from_statement=c_from.statement,
                        to_statement=c_to.statement,
                        from_status=c_from.historical_status,
                        to_status=c_to.historical_status,
                        from_version_number=c_from.version_number,
                        to_version_number=c_to.version_number,
                    )
                )
            elif (
                c_from.claim_version_id != c_to.claim_version_id
                or c_from.historical_status != c_to.historical_status
            ):
                modified.append(
                    ClaimDiffItem(
                        claim_id=cid,
                        claim_key=c_to.claim_key,
                        change_type="modified",
                        from_statement=c_from.statement,
                        to_statement=c_to.statement,
                        from_status=c_from.historical_status,
                        to_status=c_to.historical_status,
                        from_version_number=c_from.version_number,
                        to_version_number=c_to.version_number,
                    )
                )

    new_doc_rows = (
        db.execute(
            text(
                """
                SELECT d.id AS document_id, dv.id AS document_version_id, d.title,
                       dv.version_number, d.source_type, dv.content_sha256,
                       dv.created_at AS uploaded_at, dv.valid_from, dv.valid_until
                FROM public.documents d
                JOIN public.document_versions dv ON dv.document_id = d.id
                WHERE d.org_id = :org_id
                  AND dv.created_at > :from_ts
                  AND dv.created_at <= :to_ts
                ORDER BY dv.created_at DESC
                """
            ),
            {"org_id": str(org_id), "from_ts": from_ts, "to_ts": to_ts},
        )
        .mappings()
        .all()
    )

    return TimeMachineCompareResponse(
        from_ts=from_ts,
        to_ts=to_ts,
        added_claims=added,
        modified_claims=modified,
        retired_or_expired_claims=retired_or_expired,
        new_document_versions=[HistoricalDocumentItem(**r) for r in new_doc_rows],
    )


def ask_historical(
    db: Session, user: AuthenticatedUser, org_id: UUID, payload: HistoricalAskRequest
) -> KnowledgeAnswerResponse:
    """Answer a question strictly as of `payload.as_of` without leaking future claims."""
    return answer_service.ask_question(
        db,
        user,
        org_id,
        AskQuestionRequest(question=payload.question, as_of=payload.as_of),
    )
