import json
import re
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.providers import AIProviderError, get_embedding_provider, get_llm_provider
from app.core.security import AuthenticatedUser
from app.schemas.answers import (
    AnswerCitationResponse,
    AskQuestionRequest,
    KnowledgeAnswerResponse,
    RelevantContradictionResponse,
)
from app.services.orgs import ensure_profile, get_organization

_STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
    "is", "are", "was", "were", "do", "does", "did", "the", "a", "an",
    "our", "your", "their", "for", "of", "in", "on", "at", "to", "from",
    "with", "by", "about", "and", "or", "can", "policy", "current",
}


def _extract_keywords(question: str) -> List[str]:
    tokens = re.findall(r"[a-zA-Z0-9]+", question.lower())
    kws = [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]
    return kws[:10]


def _classify_evidence_status(lifecycle_status: str, is_disputed: bool) -> str:
    if is_disputed or lifecycle_status == "disputed":
        return "disputed"
    if lifecycle_status in ("superseded", "retired", "expired"):
        return "outdated"
    if lifecycle_status in ("active", "verified"):
        return "verified"
    return "unverified"


def _retrieve_candidate_claims(
    db: Session, org_id: UUID, question: str, as_of: datetime, limit: int = 8
) -> List[dict]:
    keywords = _extract_keywords(question)

    # Optional vector retrieval when Gemini embedding key is available
    vector_scores: Dict[UUID, float] = {}
    embedder = get_embedding_provider()
    if embedder:
        try:
            q_vec = embedder.embed_texts([question])[0]
            vec_literal = "[" + ",".join(f"{x:.8f}" for x in q_vec) + "]"
            vec_rows = (
                db.execute(
                    text(
                        """
                        SELECT owner_id, 1 - (embedding <=> CAST(:qvec AS vector)) AS sim
                        FROM public.embeddings
                        WHERE org_id = :org_id AND owner_type = 'claim_version'
                        ORDER BY embedding <=> CAST(:qvec AS vector)
                        LIMIT 10
                        """
                    ),
                    {"org_id": str(org_id), "qvec": vec_literal},
                )
                .mappings()
                .all()
            )
            for r in vec_rows:
                if r["sim"] >= 0.45:
                    vector_scores[r["owner_id"]] = float(r["sim"])
        except AIProviderError:
            pass

    rows = (
        db.execute(
            text(
                """
                SELECT c.id AS claim_id, c.claim_key, c.lifecycle_status,
                       cv.id AS claim_version_id, cv.statement, cv.confidence,
                       cv.subject, cv.predicate, cv.value, cv.unit,
                       cv.condition_scope, cv.effective_date
                FROM public.claims c
                JOIN public.claim_versions cv ON cv.claim_id = c.id
                WHERE c.org_id = :org_id
                  AND c.created_at <= :as_of
                  AND cv.valid_from <= :as_of
                  AND (cv.valid_until IS NULL OR cv.valid_until > :as_of)
                ORDER BY cv.version_number DESC
                """
            ),
            {"org_id": str(org_id), "as_of": as_of},
        )
        .mappings()
        .all()
    )

    # Deduplicate to latest version per claim_id as_of timestamp and score relevance
    seen_claims = set()
    scored: List[Tuple[float, dict]] = []
    for r in rows:
        if r["claim_id"] in seen_claims:
            continue
        seen_claims.add(r["claim_id"])

        haystack = " ".join(
            str(x)
            for x in (
                r["claim_key"],
                r["statement"],
                r["subject"],
                r["predicate"],
                r["value"],
                r["condition_scope"],
            )
            if x
        ).lower()

        kw_hits = sum(1 for kw in keywords if kw in haystack)
        kw_score = (kw_hits / max(len(keywords), 1)) if keywords else 0.0
        vec_score = vector_scores.get(r["claim_version_id"], 0.0)
        total_score = max(kw_score, vec_score)

        if (keywords and kw_hits >= 1 and total_score >= 0.2) or vec_score >= 0.50:
            scored.append((total_score, dict(r)))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [item[1] for item in scored[:limit]]


def _synthesize_grounded_answer(
    question: str,
    citations: List[AnswerCitationResponse],
    contradictions: List[RelevantContradictionResponse],
) -> Tuple[str, float]:
    """Generate a dispute-aware, citation-grounded answer using Gemini (or deterministic fallback if unconfigured)."""
    verified = [c for c in citations if c.evidence_status == "verified"]
    disputed = [c for c in citations if c.evidence_status == "disputed"]
    unverified = [c for c in citations if c.evidence_status == "unverified"]
    outdated = [c for c in citations if c.evidence_status == "outdated"]

    try:
        llm = get_llm_provider()
        context_lines = []
        for c in citations:
            context_lines.append(
                f"[{c.claim_key}] (status={c.evidence_status}, lifecycle={c.lifecycle_status.value}, "
                f"conf={c.confidence:.2f}, source={c.document_title or 'N/A'} {c.locator or ''}): {c.statement}"
            )
        if contradictions:
            context_lines.append("\nUnresolved Contradictions:")
            for x in contradictions:
                context_lines.append(
                    f"- {x.claim_a_key} vs {x.claim_b_key} ({x.contradiction_type}, {x.status}): {x.description}"
                )

        system = (
            "You are Z-Brain's Dispute-Aware Knowledge Assistant. Return ONLY JSON: "
            '{"answer_text": "...", "confidence": 0.0-1.0}. '
            "Rules:\n"
            "1. Answer ONLY using the provided claims and cite them inline as [CLM-XXX].\n"
            "2. NEVER invent facts, numbers, or citations.\n"
            "3. Distinguish verified/active claims from unverified or outdated claims.\n"
            "4. If there are unresolved contradictions, present BOTH conflicting claims clearly and NEVER pick a winner."
        )
        out = llm.generate_json(system, f"Question: {question}\n\nEvidence:\n" + "\n".join(context_lines))
        answer_text = str(out.get("answer_text") or "").strip()
        if answer_text:
            conf = min(max(float(out.get("confidence", 0.7)), 0.0), 1.0)
            if contradictions:
                conf = min(conf, 0.55)
            return answer_text, round(conf, 3)
    except AIProviderError:
        pass

    # Deterministic, strictly grounded synthesis when no external LLM key is configured
    sections: List[str] = []
    if contradictions:
        sections.append(
            "Warning: Unresolved contradictions were detected in the relevant company knowledge. "
            "Both conflicting positions are presented below:"
        )
        for x in contradictions:
            sections.append(
                f"• Conflict ({x.contradiction_type or 'dispute'}, {x.status}): "
                f"[{x.claim_a_key}] \"{x.claim_a_statement}\" vs [{x.claim_b_key}] \"{x.claim_b_statement}\""
            )

    if verified:
        sections.append("Verified / Active Knowledge:")
        for c in verified:
            sections.append(f"• [{c.claim_key}] {c.statement}")

    if disputed:
        sections.append("Disputed Claims:")
        for c in disputed:
            sections.append(f"• [{c.claim_key}] {c.statement}")

    if unverified:
        sections.append("Unverified (Proposed / Under Review) Claims:")
        for c in unverified:
            sections.append(f"• [{c.claim_key}] {c.statement}")

    if outdated:
        sections.append("Outdated / Historical Claims:")
        for c in outdated:
            sections.append(f"• [{c.claim_key}] {c.statement}")

    avg_conf = sum(c.confidence for c in citations) / max(len(citations), 1)
    if contradictions or disputed:
        avg_conf = min(avg_conf, 0.50)
    elif not verified and unverified:
        avg_conf = min(avg_conf, 0.65)

    return "\n".join(sections), round(avg_conf, 3)


def ask_question(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    payload: AskQuestionRequest,
) -> KnowledgeAnswerResponse:
    get_organization(db, user, org_id)
    can_ask = db.execute(
        text("SELECT public.has_org_role(:org_id, 'reviewer', 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not can_ask:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Viewers cannot submit new knowledge queries.",
        )
    ensure_profile(db, user)

    as_of = payload.as_of or datetime.now(timezone.utc)
    candidates = _retrieve_candidate_claims(db, org_id, payload.question, as_of)

    query_id = uuid4()
    answer_id = uuid4()

    db.execute(
        text(
            "INSERT INTO public.knowledge_queries (id, org_id, question_text, as_of, asked_by) "
            "VALUES (:id, :org_id, :q, :as_of, :asked_by)"
        ),
        {
            "id": str(query_id),
            "org_id": str(org_id),
            "q": payload.question.strip(),
            "as_of": as_of,
            "asked_by": str(user.id),
        },
    )

    if not candidates:
        insufficient_msg = (
            "Insufficient evidence: No verified or relevant claims in this organization's "
            "knowledge base match your question."
        )
        ans_row = (
            db.execute(
                text(
                    "INSERT INTO public.knowledge_answers (id, org_id, query_id, answer_text, confidence, has_disputes) "
                    "VALUES (:id, :org_id, :qid, :txt, 0.000, false) "
                    "RETURNING created_at"
                ),
                {"id": str(answer_id), "org_id": str(org_id), "qid": str(query_id), "txt": insufficient_msg},
            )
            .mappings()
            .one()
        )
        return KnowledgeAnswerResponse(
            query_id=query_id,
            answer_id=answer_id,
            question_text=payload.question.strip(),
            as_of=as_of,
            answer_text=insufficient_msg,
            confidence=0.0,
            has_disputes=False,
            insufficient_evidence=True,
            evidence_summary="insufficient_evidence",
            citations=[],
            contradictions=[],
            created_at=ans_row["created_at"],
        )

    cv_ids = [str(c["claim_version_id"]) for c in candidates]
    contradiction_rows = (
        db.execute(
            text(
                """
                SELECT x.id, ca.claim_key AS claim_a_key, cva.statement AS claim_a_statement,
                       cb.claim_key AS claim_b_key, cvb.statement AS claim_b_statement,
                       x.contradiction_type, x.severity, x.status, x.description,
                       x.claim_version_a_id, x.claim_version_b_id
                FROM public.contradictions x
                JOIN public.claim_versions cva ON cva.id = x.claim_version_a_id
                JOIN public.claims ca ON ca.id = cva.claim_id
                JOIN public.claim_versions cvb ON cvb.id = x.claim_version_b_id
                JOIN public.claims cb ON cb.id = cvb.claim_id
                WHERE x.org_id = :org_id
                  AND x.status IN ('open', 'reviewing', 'confirmed')
                  AND (x.claim_version_a_id = ANY(CAST(:cv_ids AS uuid[]))
                       OR x.claim_version_b_id = ANY(CAST(:cv_ids AS uuid[])))
                """
            ),
            {"org_id": str(org_id), "cv_ids": cv_ids},
        )
        .mappings()
        .all()
    )

    disputed_cv_ids = set()
    relevant_contradictions: List[RelevantContradictionResponse] = []
    for xr in contradiction_rows:
        disputed_cv_ids.add(xr["claim_version_a_id"])
        disputed_cv_ids.add(xr["claim_version_b_id"])
        relevant_contradictions.append(
            RelevantContradictionResponse(
                id=xr["id"],
                claim_a_key=xr["claim_a_key"],
                claim_a_statement=xr["claim_a_statement"],
                claim_b_key=xr["claim_b_key"],
                claim_b_statement=xr["claim_b_statement"],
                contradiction_type=xr["contradiction_type"],
                severity=xr["severity"],
                status=xr["status"],
                description=xr["description"],
            )
        )

    citations: List[AnswerCitationResponse] = []
    for c in candidates:
        ev = (
            db.execute(
                text(
                    """
                    SELECT es.id, es.document_version_id, dv.document_id,
                           d.title AS document_title, es.locator, es.excerpt, es.integrity_ok
                    FROM public.evidence_spans es
                    JOIN public.document_versions dv ON dv.id = es.document_version_id
                    JOIN public.documents d ON d.id = dv.document_id
                    WHERE es.claim_version_id = :cv_id AND es.org_id = :org_id
                    ORDER BY es.created_at ASC
                    LIMIT 1
                    """
                ),
                {"cv_id": str(c["claim_version_id"]), "org_id": str(org_id)},
            )
            .mappings()
            .first()
        )
        is_disp = (c["lifecycle_status"] == "disputed") or (c["claim_version_id"] in disputed_cv_ids)
        ev_status = _classify_evidence_status(c["lifecycle_status"], is_disp)
        citations.append(
            AnswerCitationResponse(
                claim_id=c["claim_id"],
                claim_key=c["claim_key"],
                claim_version_id=c["claim_version_id"],
                statement=c["statement"],
                lifecycle_status=c["lifecycle_status"],
                evidence_status=ev_status,
                confidence=float(c["confidence"]),
                is_disputed=is_disp,
                evidence_span_id=ev["id"] if ev else None,
                document_id=ev["document_id"] if ev else None,
                document_title=ev["document_title"] if ev else None,
                locator=ev["locator"] if ev else None,
                excerpt=ev["excerpt"] if ev else None,
                integrity_ok=ev["integrity_ok"] if ev else None,
            )
        )

    answer_text, confidence = _synthesize_grounded_answer(
        payload.question.strip(), citations, relevant_contradictions
    )

    ans_row = (
        db.execute(
            text(
                "INSERT INTO public.knowledge_answers (id, org_id, query_id, answer_text, confidence, has_disputes) "
                "VALUES (:id, :org_id, :qid, :txt, :conf, :disp) "
                "RETURNING created_at"
            ),
            {
                "id": str(answer_id),
                "org_id": str(org_id),
                "qid": str(query_id),
                "txt": answer_text,
                "conf": confidence,
                "disp": bool(relevant_contradictions) or any(c.is_disputed for c in citations),
            },
        )
        .mappings()
        .one()
    )

    for cit in citations:
        db.execute(
            text(
                """
                INSERT INTO public.answer_citations (org_id, answer_id, claim_version_id, evidence_span_id)
                VALUES (:org_id, :ans_id, :cv_id, :ev_id)
                ON CONFLICT (answer_id, claim_version_id) DO NOTHING
                """
            ),
            {
                "org_id": str(org_id),
                "ans_id": str(answer_id),
                "cv_id": str(cit.claim_version_id),
                "ev_id": str(cit.evidence_span_id) if cit.evidence_span_id else None,
            },
        )

    has_disputes = db.execute(
        text("SELECT has_disputes FROM public.knowledge_answers WHERE id = :id"),
        {"id": str(answer_id)},
    ).scalar()

    if has_disputes or relevant_contradictions:
        ev_summary = "disputed"
    elif any(c.evidence_status == "verified" for c in citations):
        ev_summary = "verified"
    else:
        ev_summary = "partial_unverified"

    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'knowledge_query_answered', 'other', :qid, CAST(:meta AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "qid": str(query_id),
            "meta": json.dumps({"citation_count": len(citations), "has_disputes": bool(has_disputes)}),
        },
    )

    return KnowledgeAnswerResponse(
        query_id=query_id,
        answer_id=answer_id,
        question_text=payload.question.strip(),
        as_of=as_of,
        answer_text=answer_text,
        confidence=confidence,
        has_disputes=bool(has_disputes),
        insufficient_evidence=False,
        evidence_summary=ev_summary,
        citations=citations,
        contradictions=relevant_contradictions,
        created_at=ans_row["created_at"],
    )


def list_query_history(
    db: Session, user: AuthenticatedUser, org_id: UUID, limit: int = 25
) -> List[KnowledgeAnswerResponse]:
    get_organization(db, user, org_id)
    rows = (
        db.execute(
            text(
                """
                SELECT q.id AS query_id, a.id AS answer_id, q.question_text, q.as_of,
                       a.answer_text, a.confidence, a.has_disputes, a.created_at
                FROM public.knowledge_queries q
                JOIN public.knowledge_answers a ON a.query_id = q.id
                WHERE q.org_id = :org_id
                ORDER BY q.created_at DESC
                LIMIT :limit
                """
            ),
            {"org_id": str(org_id), "limit": min(max(limit, 1), 100)},
        )
        .mappings()
        .all()
    )
    results: List[KnowledgeAnswerResponse] = []
    for r in rows:
        cit_rows = (
            db.execute(
                text(
                    """
                    SELECT c.id AS claim_id, c.claim_key, cv.id AS claim_version_id,
                           cv.statement, c.lifecycle_status, cv.confidence,
                           ac.is_disputed, ac.evidence_span_id,
                           dv.document_id, d.title AS document_title,
                           es.locator, es.excerpt, es.integrity_ok
                    FROM public.answer_citations ac
                    JOIN public.claim_versions cv ON cv.id = ac.claim_version_id
                    JOIN public.claims c ON c.id = cv.claim_id
                    LEFT JOIN public.evidence_spans es ON es.id = ac.evidence_span_id
                    LEFT JOIN public.document_versions dv ON dv.id = es.document_version_id
                    LEFT JOIN public.documents d ON d.id = dv.document_id
                    WHERE ac.answer_id = :ans_id
                    """
                ),
                {"ans_id": str(r["answer_id"])},
            )
            .mappings()
            .all()
        )
        cits = [
            AnswerCitationResponse(
                **cr,
                evidence_status=_classify_evidence_status(cr["lifecycle_status"], cr["is_disputed"]),
            )
            for cr in cit_rows
        ]
        insuff = len(cits) == 0
        summary = (
            "insufficient_evidence"
            if insuff
            else ("disputed" if r["has_disputes"] else "verified")
        )
        results.append(
            KnowledgeAnswerResponse(
                **r,
                insufficient_evidence=insuff,
                evidence_summary=summary,
                citations=cits,
                contradictions=[],
            )
        )
    return results
