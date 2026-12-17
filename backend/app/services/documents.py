import json
from typing import List, Optional
from uuid import UUID, uuid4

from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.security import AuthenticatedUser
from app.schemas.documents import (
    DocumentChunkResponse,
    DocumentDetailResponse,
    DocumentSourceType,
    DocumentSummary,
    DocumentUploadResponse,
    DocumentVersionSummary,
    IngestionJobResponse,
    OCRVerifyRequest,
)
from app.services.extraction import (
    DocumentValidationError,
    chunk_text,
    compute_sha256,
    extract_and_chunk,
)
from app.services.orgs import ensure_profile, get_organization


def _require_editor_role(db: Session, org_id: UUID) -> None:
    allowed = db.execute(
        text("SELECT public.has_org_role(:org_id, 'editor', 'admin', 'owner')"),
        {"org_id": str(org_id)},
    ).scalar()
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only editors, admins, or owners can upload or modify documents.",
        )


def _get_doc_summary(db: Session, org_id: UUID, doc_id: UUID) -> DocumentSummary:
    row = (
        db.execute(
            text(
                """
                SELECT d.id, d.org_id, d.title, d.source_type, d.source_uri,
                       d.content_sha256, d.status, d.current_version_id,
                       d.ingested_at, d.created_by, d.created_at, d.updated_at,
                       (SELECT count(*) FROM public.document_versions dv WHERE dv.document_id = d.id) AS version_count
                FROM public.documents d
                WHERE d.id = :doc_id AND d.org_id = :org_id
                """
            ),
            {"doc_id": str(doc_id), "org_id": str(org_id)},
        )
        .mappings()
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    return DocumentSummary(**row)


def _get_version_summary(db: Session, version_id: UUID) -> DocumentVersionSummary:
    row = (
        db.execute(
            text(
                """
                SELECT dv.id, dv.document_id, dv.version_number, dv.content_sha256,
                       dv.mime_type, dv.byte_size, dv.storage_path,
                       dv.valid_from, dv.valid_until, dv.created_by, dv.created_at,
                       (SELECT count(*) FROM public.document_chunks dc WHERE dc.document_version_id = dv.id) AS chunk_count
                FROM public.document_versions dv
                WHERE dv.id = :ver_id
                """
            ),
            {"ver_id": str(version_id)},
        )
        .mappings()
        .one()
    )
    return DocumentVersionSummary(**row)


def _get_latest_job(db: Session, org_id: UUID, doc_id: UUID) -> IngestionJobResponse:
    row = (
        db.execute(
            text(
                """
                SELECT id, org_id, document_id, status, error_message, started_at, finished_at, created_at
                FROM public.ingestion_jobs
                WHERE org_id = :org_id AND document_id = :doc_id
                ORDER BY created_at DESC
                LIMIT 1
                """
            ),
            {"org_id": str(org_id), "doc_id": str(doc_id)},
        )
        .mappings()
        .first()
    )
    if row:
        return IngestionJobResponse(**row)
    # Fallback synthetic-free lookup should always find a job; if none, create none and raise
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Ingestion job not found.")


def list_documents(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    search: Optional[str] = None,
    doc_status: Optional[str] = None,
    source_type: Optional[str] = None,
) -> List[DocumentSummary]:
    get_organization(db, user, org_id)
    query = """
        SELECT d.id, d.org_id, d.title, d.source_type, d.source_uri,
               d.content_sha256, d.status, d.current_version_id,
               d.ingested_at, d.created_by, d.created_at, d.updated_at,
               (SELECT count(*) FROM public.document_versions dv WHERE dv.document_id = d.id) AS version_count
        FROM public.documents d
        WHERE d.org_id = :org_id
    """
    params: dict = {"org_id": str(org_id)}
    if search and search.strip():
        query += " AND d.title ILIKE :search"
        params["search"] = f"%{search.strip()}%"
    if doc_status:
        query += " AND d.status = CAST(:status AS public.document_status)"
        params["status"] = doc_status
    if source_type:
        query += " AND d.source_type = CAST(:source_type AS public.document_source_type)"
        params["source_type"] = source_type
    query += " ORDER BY d.updated_at DESC"

    rows = db.execute(text(query), params).mappings().all()
    return [DocumentSummary(**r) for r in rows]


def get_document_detail(
    db: Session, user: AuthenticatedUser, org_id: UUID, doc_id: UUID
) -> DocumentDetailResponse:
    get_organization(db, user, org_id)
    summary = _get_doc_summary(db, org_id, doc_id)

    versions_rows = (
        db.execute(
            text(
                """
                SELECT dv.id, dv.document_id, dv.version_number, dv.content_sha256,
                       dv.mime_type, dv.byte_size, dv.storage_path,
                       dv.valid_from, dv.valid_until, dv.created_by, dv.created_at,
                       (SELECT count(*) FROM public.document_chunks dc WHERE dc.document_version_id = dv.id) AS chunk_count
                FROM public.document_versions dv
                WHERE dv.document_id = :doc_id AND dv.org_id = :org_id
                ORDER BY dv.version_number DESC
                """
            ),
            {"doc_id": str(doc_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    versions = [DocumentVersionSummary(**r) for r in versions_rows]

    extracted_text: Optional[str] = None
    current_version: Optional[DocumentVersionSummary] = None
    chunks: List[DocumentChunkResponse] = []

    if summary.current_version_id:
        current_version = next((v for v in versions if v.id == summary.current_version_id), None)
        extracted_text = db.execute(
            text("SELECT extracted_text FROM public.document_versions WHERE id = :vid"),
            {"vid": str(summary.current_version_id)},
        ).scalar()
        chunk_rows = (
            db.execute(
                text(
                    """
                    SELECT id, document_version_id, chunk_index, content, token_count,
                           char_start, char_end, page_number
                    FROM public.document_chunks
                    WHERE document_version_id = :vid AND org_id = :org_id
                    ORDER BY chunk_index ASC
                    """
                ),
                {"vid": str(summary.current_version_id), "org_id": str(org_id)},
            )
            .mappings()
            .all()
        )
        chunks = [DocumentChunkResponse(**r) for r in chunk_rows]

    job_rows = (
        db.execute(
            text(
                """
                SELECT id, org_id, document_id, status, error_message, started_at, finished_at, created_at
                FROM public.ingestion_jobs
                WHERE document_id = :doc_id AND org_id = :org_id
                ORDER BY created_at DESC
                """
            ),
            {"doc_id": str(doc_id), "org_id": str(org_id)},
        )
        .mappings()
        .all()
    )
    jobs = [IngestionJobResponse(**r) for r in job_rows]

    return DocumentDetailResponse(
        **summary.model_dump(),
        extracted_text=extracted_text,
        ocr_metadata=get_ocr_metadata(db, org_id, doc_id, summary.current_version_id),
        current_version=current_version,
        versions=versions,
        chunks=chunks,
        jobs=jobs,
    )


def upload_document(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    filename: str,
    file_bytes: bytes,
    title: Optional[str] = None,
    source_type: DocumentSourceType = DocumentSourceType.upload,
    document_id: Optional[UUID] = None,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> DocumentUploadResponse:
    get_organization(db, user, org_id)
    _require_editor_role(db, org_id)
    ensure_profile(db, user)

    try:
        canonical_mime, extraction = extract_and_chunk(
            filename, file_bytes, max_chars=max_chars, overlap_chars=overlap_chars
        )
    except DocumentValidationError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    sha256 = compute_sha256(file_bytes)
    doc_title = (title or filename).strip()[:500]
    if not doc_title:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Document title cannot be empty.")

    # Check org-wide duplicate SHA-256 first
    existing_org_doc = (
        db.execute(
            text(
                """
                SELECT id, current_version_id
                FROM public.documents
                WHERE org_id = :org_id AND content_sha256 = :sha
                """
            ),
            {"org_id": str(org_id), "sha": sha256},
        )
        .mappings()
        .first()
    )
    if existing_org_doc:
        existing_id = existing_org_doc["id"]
        doc_summary = _get_doc_summary(db, org_id, existing_id)
        ver_id = existing_org_doc["current_version_id"]
        ver_summary = _get_version_summary(db, ver_id)
        job_summary = _get_latest_job(db, org_id, existing_id)
        reason = (
            "identical_version_exists"
            if document_id and existing_id == document_id
            else "identical_document_exists"
        )
        return DocumentUploadResponse(
            duplicate=True,
            duplicate_reason=reason,
            document=doc_summary,
            version=ver_summary,
            job=job_summary,
        )

    if document_id is not None:
        # Adding a new version to an existing document
        parent = _get_doc_summary(db, org_id, document_id)
        dup_ver = (
            db.execute(
                text(
                    """
                    SELECT id FROM public.document_versions
                    WHERE document_id = :doc_id AND content_sha256 = :sha
                    """
                ),
                {"doc_id": str(document_id), "sha": sha256},
            )
            .mappings()
            .first()
        )
        if dup_ver:
            ver_summary = _get_version_summary(db, dup_ver["id"])
            job_summary = _get_latest_job(db, org_id, document_id)
            return DocumentUploadResponse(
                duplicate=True,
                duplicate_reason="identical_version_exists",
                document=parent,
                version=ver_summary,
                job=job_summary,
            )

        next_ver_num = db.execute(
            text(
                "SELECT COALESCE(MAX(version_number), 0) + 1 FROM public.document_versions WHERE document_id = :doc_id"
            ),
            {"doc_id": str(document_id)},
        ).scalar()

        # Close previous active version validity window without overwriting it
        if parent.current_version_id:
            db.execute(
                text(
                    """
                    UPDATE public.document_versions
                    SET valid_until = GREATEST(clock_timestamp(), valid_from + interval '1 microsecond')
                    WHERE id = :prev_id AND valid_until IS NULL
                    """
                ),
                {"prev_id": str(parent.current_version_id)},
            )
        target_doc_id = document_id
    else:
        target_doc_id = uuid4()
        next_ver_num = 1
        db.execute(
            text(
                """
                INSERT INTO public.documents (
                    id, org_id, title, source_type, content_sha256, status, created_by
                )
                VALUES (
                    :id, :org_id, :title, CAST(:source_type AS public.document_source_type),
                    :sha, 'processing', :created_by
                )
                """
            ),
            {
                "id": str(target_doc_id),
                "org_id": str(org_id),
                "title": doc_title,
                "source_type": source_type.value,
                "sha": sha256,
                "created_by": str(user.id),
            },
        )

    ver_id = uuid4()
    storage_path = f"{org_id}/{target_doc_id}/v{next_ver_num}/{filename}"
    db.execute(
        text(
            """
            INSERT INTO public.document_versions (
                id, org_id, document_id, version_number, content_sha256,
                mime_type, byte_size, storage_path, extracted_text, created_by
            )
            VALUES (
                :id, :org_id, :doc_id, :ver_num, :sha,
                :mime, :byte_size, :storage_path, :extracted_text, :created_by
            )
            """
        ),
        {
            "id": str(ver_id),
            "org_id": str(org_id),
            "doc_id": str(target_doc_id),
            "ver_num": next_ver_num,
            "sha": sha256,
            "mime": canonical_mime,
            "byte_size": len(file_bytes),
            "storage_path": storage_path,
            "extracted_text": extraction.extracted_text,
            "created_by": str(user.id),
        },
    )

    for ch in extraction.chunks:
        db.execute(
            text(
                """
                INSERT INTO public.document_chunks (
                    org_id, document_version_id, chunk_index, content,
                    token_count, char_start, char_end, page_number
                )
                VALUES (
                    :org_id, :ver_id, :chunk_index, :content,
                    :token_count, :char_start, :char_end, :page_number
                )
                """
            ),
            {
                "org_id": str(org_id),
                "ver_id": str(ver_id),
                "chunk_index": ch.chunk_index,
                "content": ch.content,
                "token_count": ch.token_count,
                "char_start": ch.char_start,
                "char_end": ch.char_end,
                "page_number": ch.page_number,
            },
        )

    db.execute(
        text(
            """
            UPDATE public.documents
            SET current_version_id = :ver_id,
                content_sha256 = :sha,
                status = 'ready',
                ingested_at = now()
            WHERE id = :doc_id AND org_id = :org_id
            """
        ),
        {"ver_id": str(ver_id), "sha": sha256, "doc_id": str(target_doc_id), "org_id": str(org_id)},
    )

    job_id = uuid4()
    db.execute(
        text(
            """
            INSERT INTO public.ingestion_jobs (
                id, org_id, document_id, status, started_at, finished_at, created_by
            )
            VALUES (
                :id, :org_id, :doc_id, 'succeeded', now(), now(), :created_by
            )
            """
        ),
        {"id": str(job_id), "org_id": str(org_id), "doc_id": str(target_doc_id), "created_by": str(user.id)},
    )

    action_name = "document_version_uploaded" if document_id is not None else "document_uploaded"
    entity_type = "document_version" if document_id is not None else "document"
    entity_id = ver_id if document_id is not None else target_doc_id

    db.execute(
        text(
            """
            INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at)
            VALUES (:org_id, :actor_id, :action, :entity_type, :entity_id, CAST(:metadata AS jsonb), clock_timestamp())
            """
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "action": action_name,
            "entity_type": entity_type,
            "entity_id": str(entity_id),
            "metadata": json.dumps(
                {
                    "filename": filename,
                    "version_number": next_ver_num,
                    "sha256": sha256,
                    "chunk_count": len(extraction.chunks),
                    "ocr_metadata": extraction.ocr_metadata,
                }
            ),
        },
    )

    return DocumentUploadResponse(
        duplicate=False,
        document=_get_doc_summary(db, org_id, target_doc_id),
        version=_get_version_summary(db, ver_id),
        job=_get_latest_job(db, org_id, target_doc_id),
        ocr_metadata=extraction.ocr_metadata,
    )


def reprocess_document(
    db: Session,
    user: AuthenticatedUser,
    org_id: UUID,
    doc_id: UUID,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> DocumentDetailResponse:
    """Re-chunk the current document version without creating duplicate document or version records."""
    get_organization(db, user, org_id)
    _require_editor_role(db, org_id)
    summary = _get_doc_summary(db, org_id, doc_id)
    if not summary.current_version_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Document has no version to reprocess.")

    extracted = db.execute(
        text("SELECT extracted_text FROM public.document_versions WHERE id = :vid"),
        {"vid": str(summary.current_version_id)},
    ).scalar()
    if not extracted:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No extracted text available for reprocessing.")

    chunks = chunk_text(extracted, [], max_chars=max_chars, overlap_chars=overlap_chars)
    db.execute(
        text("DELETE FROM public.document_chunks WHERE document_version_id = :vid AND org_id = :org_id"),
        {"vid": str(summary.current_version_id), "org_id": str(org_id)},
    )
    for ch in chunks:
        db.execute(
            text(
                """
                INSERT INTO public.document_chunks (
                    org_id, document_version_id, chunk_index, content,
                    token_count, char_start, char_end, page_number
                )
                VALUES (
                    :org_id, :ver_id, :chunk_index, :content,
                    :token_count, :char_start, :char_end, :page_number
                )
                """
            ),
            {
                "org_id": str(org_id),
                "ver_id": str(summary.current_version_id),
                "chunk_index": ch.chunk_index,
                "content": ch.content,
                "token_count": ch.token_count,
                "char_start": ch.char_start,
                "char_end": ch.char_end,
                "page_number": ch.page_number,
            },
        )

    db.execute(
        text(
            "INSERT INTO public.ingestion_jobs (org_id, document_id, status, started_at, finished_at, created_by) "
            "VALUES (:org_id, :doc_id, 'succeeded', now(), now(), :created_by)"
        ),
        {"org_id": str(org_id), "doc_id": str(doc_id), "created_by": str(user.id)},
    )
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata) "
            "VALUES (:org_id, :actor_id, 'document_reprocessed', 'document', :entity_id, CAST(:metadata AS jsonb))"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(doc_id),
            "metadata": json.dumps({"chunk_count": len(chunks)}),
        },
    )
    return get_document_detail(db, user, org_id, doc_id)


def get_ocr_metadata(
    db: Session, org_id: UUID, doc_id: UUID, version_id: Optional[UUID]
) -> Optional[dict]:
    if version_id:
        sql = """
            SELECT metadata
            FROM public.audit_logs
            WHERE org_id = :org_id
              AND action IN ('document_uploaded', 'document_version_uploaded', 'document_ocr_verified')
              AND (entity_id = :doc_id OR entity_id = :ver_id)
            ORDER BY created_at DESC
            LIMIT 1
        """
        params = {"org_id": str(org_id), "doc_id": str(doc_id), "ver_id": str(version_id)}
    else:
        sql = """
            SELECT metadata
            FROM public.audit_logs
            WHERE org_id = :org_id
              AND action IN ('document_uploaded', 'document_version_uploaded', 'document_ocr_verified')
              AND entity_id = :doc_id
            ORDER BY created_at DESC
            LIMIT 1
        """
        params = {"org_id": str(org_id), "doc_id": str(doc_id)}
    meta = db.execute(text(sql), params).scalar()
    if isinstance(meta, dict):
        return meta.get("ocr_metadata")
    return None


def verify_ocr_document(
    db: Session, user: AuthenticatedUser, org_id: UUID, doc_id: UUID, payload: OCRVerifyRequest
) -> DocumentDetailResponse:
    """Save human-verified/corrected OCR text, re-chunk, and unlock claim extraction."""
    get_organization(db, user, org_id)
    _require_editor_role(db, org_id)
    ensure_profile(db, user)

    summary = _get_doc_summary(db, org_id, doc_id)
    if not summary.current_version_id:
        raise HTTPException(status_code=404, detail="Document has no active version.")

    corrected = payload.corrected_text.strip()
    db.execute(
        text("UPDATE public.document_versions SET extracted_text = :txt WHERE id = :vid AND org_id = :org_id"),
        {"txt": corrected, "vid": str(summary.current_version_id), "org_id": str(org_id)},
    )
    chunks = chunk_text(corrected, [])
    db.execute(
        text("DELETE FROM public.document_chunks WHERE document_version_id = :vid AND org_id = :org_id"),
        {"vid": str(summary.current_version_id), "org_id": str(org_id)},
    )
    for ch in chunks:
        db.execute(
            text(
                """
                INSERT INTO public.document_chunks (
                    org_id, document_version_id, chunk_index, content,
                    token_count, char_start, char_end, page_number
                )
                VALUES (
                    :org_id, :ver_id, :chunk_index, :content,
                    :token_count, :char_start, :char_end, :page_number
                )
                """
            ),
            {
                "org_id": str(org_id),
                "ver_id": str(summary.current_version_id),
                "chunk_index": ch.chunk_index,
                "content": ch.content,
                "token_count": ch.token_count,
                "char_start": ch.char_start,
                "char_end": ch.char_end,
                "page_number": ch.page_number,
            },
        )

    existing_ocr = get_ocr_metadata(db, org_id, doc_id, summary.current_version_id) or {}
    updated_ocr = {
        **existing_ocr,
        "requires_verification": False,
        "verified_by_human": True,
        "verified_by": user.email,
        "verification_notes": payload.notes,
    }
    db.execute(
        text(
            "INSERT INTO public.audit_logs (org_id, actor_id, action, entity_type, entity_id, metadata, created_at) "
            "VALUES (:org_id, :actor_id, 'document_ocr_verified', 'document', :entity_id, CAST(:metadata AS jsonb), clock_timestamp())"
        ),
        {
            "org_id": str(org_id),
            "actor_id": str(user.id),
            "entity_id": str(doc_id),
            "metadata": json.dumps({"ocr_metadata": updated_ocr, "chunk_count": len(chunks)}),
        },
    )
    return get_document_detail(db, user, org_id, doc_id)
