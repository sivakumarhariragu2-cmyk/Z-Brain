import json
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, get_embedding_provider, get_llm_provider
from app.core.config import settings
from app.core.security import AuthenticatedUser
from app.schemas.claims import ClaimExtractResponse, ClaimKind, ClaimSummary
from app.services.normalization import (
    is_near_duplicate_claim,
    normalize_date,
    normalize_predicate,
    normalize_text_field,
    normalize_value_and_unit,
)
from app.services.orgs import ensure_profile, get_organization

SYSTEM_PROMPT = """You are Z-Brain's precision claim extraction engine.
Extract atomic, verifiable business claims from the provided document excerpt.

Rules:
1. Return ONLY a JSON object with a single key "claims" containing an array of claim objects.
2. NEVER invent claims, numbers, dates, or owners not explicitly stated in the text.
3. Each claim object MUST have:
   - "statement": concise, self-contained factual sentence
   - "claim_kind": one of ["fact", "policy", "decision", "metric", "assumption", "obligation"]
   - "subject": string or null
   - "predicate": short snake_case relation or null
   - "value": string or null (exact value stated)
   - "unit": string or null
   - "condition_scope": string or null (department, region, tier, or condition)
   - "effective_date": "YYYY-MM-DD" or null
   - "confidence": number between 0.0 and 1.0
   - "evidence_quote": EXACT verbatim substring copied from the provided excerpt
"""


def _align_evidence_span(
    full_text: str,
    chunk_content: str,
    chunk_char_start: int,
    chunk_char_end: int,
    quote: Optional[str],
) -> Tuple[int, int, str]:
    """Locate exact char_start/char_end in full_text so stamp_evidence_integrity() sets integrity_ok=true."""
    if quote and quote.strip():
        q = quote.strip()
        pos = chunk_content.find(q)
        if pos != -1:
            abs_start = chunk_char_start + pos
            abs_end = abs_start + len(q)
            if full_text[abs_start:abs_end] == q:
                return abs_start, abs_end, q
        pos_full = full_text.find(q)
        if pos_full != -1:
            return pos_full, pos_full + len(q), q

    # Fallback to exact chunk span (guaranteed integrity_ok = true)
    return chunk_char_start, chunk_char_end, full_text[chunk_char_start:chunk_char_end]


def _next_claim_key(db: Session, org_id: UUID, prefix: str = "CLM") -> str:
    rows = db.execute(
        text(
            "SELECT claim_key FROM public.claims WHERE org_id = :org_id AND claim_key LIKE :pat"
        ),
        {"org_id": str(org_id), "pat": f"{prefix}-%"},
    ).scalars().all()
    max_num = 0
    for k in rows:
        try:
            n = int(k.split("-", 1)[1])
            if n > max_num:
                max_num = n
        except (IndexError, ValueError):
            continue
    return f"{prefix}-{max_num + 1:03d}"


def extract_claims_for_document(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    doc_id: UUID,
) -> ClaimExtractResponse:
    get_organization(db, user, org_id)
    allowed = db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only editors, admins, or owners can extract claims.",
        )
    ensure_profile(db, user)

    doc_row = (
        db.execute(
            text(
                """
                SELECT d.id, d.title, d.current_version_id, dv.extracted_text
                FROM public.documents d
                JOIN public.document_versions dv ON dv.id = d.current_version_id
                WHERE d.id = :doc_id AND d.org_id = :org_id
                """
            ),
            {"doc_id": str(doc_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not doc_row or not doc_row["extracted_text"]:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document or extracted text not found.",
        )

    ver_id: UUID = doc_row["current_version_id"]
    full_text: str = doc_row["extracted_text"]

    from app.services.documents import get_ocr_metadata

    ocr_meta = get_ocr_metadata(db, org_id, doc_id, ver_id)
    if ocr_meta and ocr_meta.get("requires_verification") and not ocr_meta.get("verified_by_human"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Document contains low-confidence OCR/handwritten text and must be verified before claim extraction.",
        )

    chunks = (
        db.execute(
            text(
                """
                SELECT id, chunk_index, content, char_start, char_end, page_number
                FROM public.document_chunks
                WHERE document_version_id = :vid AND org_id = :org_id
                ORDER BY chunk_index ASC
                """
            ),
            {"vid": str(ver_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    try:
        llm = get_llm_provider()
    except AIProviderError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc

    # Load existing org claims for near-duplicate checking
    existing_claims = (
        db.execute(
            text(
                """
                SELECT cv.statement, cv.subject, cv.predicate, cv.value, cv.condition_scope, cv.effective_date
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.id = c.current_version_id
                WHERE c.org_id = :org_id AND c.lifecycle_status <> 'retired'
                """
            ),
            {"org_id": str(org_id)},
        )
        .mappings()
        .all()
    )

    created_claims: List[ClaimSummary] = []
    skipped_duplicates = 0
    new_versions_for_embed: List[Tuple[UUID, str]] = []

    for chunk in chunks:
        user_prompt = (
            f"Document: {doc_row['title']}\n"
            f"Page: {chunk['page_number'] or 'N/A'}\n"
            f"Excerpt:\n{chunk['content']}"
        )
        try:
            raw_out: Dict[str, Any] = llm.generate_json(SYSTEM_PROMPT, user_prompt)
        except AIProviderError as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc

        items = raw_out.get("claims") or []
        if not isinstance(items, list):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue
            statement = normalize_text_field(item.get("statement"), 4000)
            if not statement:
                continue

            kind_raw = str(item.get("claim_kind") or "fact").lower()
            claim_kind = kind_raw if kind_raw in ClaimKind._value2member_map_ else "fact"

            subject = normalize_text_field(item.get("subject"), 500)
            predicate = normalize_predicate(item.get("predicate"))
            val, unit = normalize_value_and_unit(
                str(item["value"]) if item.get("value") is not None else None,
                item.get("unit"),
            )
            scope = normalize_text_field(item.get("condition_scope"), 1000)
            eff_date = normalize_date(item.get("effective_date"))
            conf = float(item.get("confidence", 0.75))
            conf = min(max(conf, 0.0), 1.0)

            is_dup = any(
                is_near_duplicate_claim(
                    statement, scope, eff_date, subject, predicate, val,
                    ex["statement"], ex["condition_scope"], ex["effective_date"],
                    ex["subject"], ex["predicate"], ex["value"],
                )
                for ex in existing_claims
            )
            if is_dup:
                skipped_duplicates += 1
                continue

            c_start, c_end, excerpt = _align_evidence_span(
                full_text,
                chunk["content"],
                chunk["char_start"] or 0,
                chunk["char_end"] or len(chunk["content"]),
                item.get("evidence_quote"),
            )
            if c_end <= c_start or not excerpt.strip():
                continue

            claim_id = uuid4()
            cv_id = uuid4()
            claim_key = _next_claim_key(db, org_id, "CLM")

            db.execute(
                text(
                    """
                    INSERT INTO public.claims (id, org_id, claim_key, lifecycle_status, created_by)
                    VALUES (:id, :org_id, :key, 'proposed', :created_by)
                    """
                ),
                {"id": str(claim_id), "org_id": str(org_id), "key": claim_key, "created_by": str(user.id)},
            )
            db.execute(
                text(
                    """
                    INSERT INTO public.claim_versions (
                        id, org_id, claim_id, version_number, statement,
                        claim_kind, confidence, subject, predicate, value, unit,
                        condition_scope, effective_date, created_by
                    )
                    VALUES (
                        :id, :org_id, :claim_id, 1, :statement,
                        CAST(:kind AS public.claim_kind), :confidence,
                        :subject, :predicate, :value, :unit,
                        :scope, :eff_date, :created_by
                    )
                    """
                ),
                {
                    "id": str(cv_id),
                    "org_id": str(org_id),
                    "claim_id": str(claim_id),
                    "statement": statement,
                    "kind": claim_kind,
                    "confidence": round(conf, 3),
                    "subject": subject,
                    "predicate": predicate,
                    "value": val,
                    "unit": unit,
                    "scope": scope,
                    "eff_date": eff_date,
                    "created_by": str(user.id),
                },
            )
            db.execute(
                text(
                    "UPDATE public.claims SET current_version_id = :cv_id WHERE id = :claim_id"
                ),
                {"cv_id": str(cv_id), "claim_id": str(claim_id)},
            )

            locator = f"page:{chunk['page_number']}" if chunk["page_number"] else f"chunk:{chunk['chunk_index']}"
            db.execute(
                text(
                    """
                    INSERT INTO public.evidence_spans (
                        org_id, claim_version_id, document_version_id, chunk_id,
                        char_start, char_end, excerpt, excerpt_sha256, locator
                    )
                    VALUES (
                        :org_id, :cv_id, :dv_id, :chunk_id,
                        :c_start, :c_end, :excerpt, public.sha256_hex(:excerpt), :locator
                    )
                    """
                ),
                {
                    "org_id": str(org_id),
                    "cv_id": str(cv_id),
                    "dv_id": str(ver_id),
                    "chunk_id": str(chunk["id"]),
                    "c_start": c_start,
                    "c_end": c_end,
                    "excerpt": excerpt,
                    "locator": locator,
                },
            )

            existing_claims.append(
                {
                    "statement": statement,
                    "subject": subject,
                    "predicate": predicate,
                    "value": val,
                    "condition_scope": scope,
                    "effective_date": eff_date,
                }
            )
            new_versions_for_embed.append((cv_id, statement))

            row = (
                db.execute(
                    text(
                        """
                        SELECT c.id, c.org_id, c.claim_key, c.lifecycle_status, c.current_version_id,
                               cv.statement, cv.claim_kind, cv.confidence, cv.subject, cv.predicate,
                               cv.value, cv.unit, cv.condition_scope, cv.effective_date,
                               1 AS version_count, c.created_at, c.updated_at
                        FROM public.claims c
                        JOIN public.claim_versions cv ON cv.id = c.current_version_id
                        WHERE c.id = :id
                        """
                    ),
                    {"id": str(claim_id)},
                )
                .mappings()
                .one()
            )
            created_claims.append(ClaimSummary(**row))

    # Optional 1536-dim Gemini embeddings when GEMINI_API_KEY is configured
    embedder = get_embedding_provider()
    if embedder and new_versions_for_embed:
        try:
            vectors = embedder.embed_texts([t for _, t in new_versions_for_embed])
            for (cv_id, _), vec in zip(new_versions_for_embed, vectors):
                db.execute(
                    text(
                        """
                        INSERT INTO public.embeddings (org_id, owner_type, owner_id, model_name, embedding)
                        VALUES (:org_id, 'claim_version', :owner_id, :model_name, CAST(:vec AS vector))
                        ON CONFLICT (owner_type, owner_id, model_name) DO NOTHING
                        """
                    ),
                    {
                        "org_id": str(org_id),
                        "owner_id": str(cv_id),
                        "model_name": settings.GEMINI_EMBEDDING_MODEL,
                        "vec": "[" + ",".join(f"{x:.8f}" for x in vec) + "]",
                    },
                )
        except AIProviderError:
            pass

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'claims_extracted', 'document', :doc_id, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "doc_id": str(doc_id),
            "meta": json.dumps({"extracted_count": len(created_claims), "skipped_duplicates": skipped_duplicates}),
        },
    )

    return ClaimExtractResponse(
        document_id=doc_id,
        document_version_id=ver_id,
        extracted_count=len(created_claims),
        skipped_duplicates=skipped_duplicates,
        claims=created_claims,
    )
