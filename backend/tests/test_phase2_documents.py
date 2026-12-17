import io
from uuid import uuid4

import docx
import fitz
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.db.session import _engine
from app.main import app
from app.schemas.documents import DocumentSourceType
from app.schemas.orgs import OrgCreateRequest
from app.services import documents as doc_service
from app.services import orgs as org_service
from app.services.extraction import DocumentValidationError, extract_and_chunk

client = TestClient(app)


def _make_sample_pdf(pages: list[str]) -> bytes:
    pdf = fitz.open()
    for content in pages:
        page = pdf.new_page()
        page.insert_text((72, 72), content)
    buf = pdf.tobytes()
    pdf.close()
    return buf


def _make_sample_docx(paragraphs: list[str]) -> bytes:
    d = docx.Document()
    for p in paragraphs:
        d.add_paragraph(p)
    bio = io.BytesIO()
    d.save(bio)
    return bio.getvalue()


def test_pdf_extraction_preserves_pages_and_exact_spans():
    pdf_bytes = _make_sample_pdf([
        "Page one: Refund policy allows 14 days for enterprise customers.",
        "Page two: Escalation requires VP Finance approval above $50,000.",
    ])
    mime, res = extract_and_chunk("policy.pdf", pdf_bytes, max_chars=100, overlap_chars=10)
    assert mime == "application/pdf"
    assert res.page_count == 2
    assert len(res.chunks) >= 2
    for ch in res.chunks:
        assert res.extracted_text[ch.char_start : ch.char_end] == ch.content
        assert ch.page_number in (1, 2)


def test_docx_and_txt_extraction():
    docx_bytes = _make_sample_docx([
        "Section 1: Hybrid work policy.",
        "Employees may work remotely up to 3 days per week.",
    ])
    mime, res = extract_and_chunk("handbook.docx", docx_bytes)
    assert mime.endswith("wordprocessingml.document")
    assert "Hybrid work policy" in res.extracted_text
    assert len(res.chunks) >= 1

    txt_bytes = b"Retention policy:\r\nLogs are kept for 365 days.\r\n"
    mime_t, res_t = extract_and_chunk("retention.txt", txt_bytes)
    assert mime_t == "text/plain"
    assert "365 days" in res_t.extracted_text


def test_validation_rejects_invalid_files():
    with pytest.raises(DocumentValidationError):
        extract_and_chunk("malware.exe", b"MZ...")
    with pytest.raises(DocumentValidationError):
        extract_and_chunk("empty.txt", b"")
    with pytest.raises(DocumentValidationError):
        extract_and_chunk("spoofed.pdf", b"NOT A REAL PDF")
    with pytest.raises(DocumentValidationError):
        extract_and_chunk("binary.txt", b"hello\x00world")


def test_documents_endpoints_require_auth():
    org_id = uuid4()
    assert client.get(f"/api/v1/orgs/{org_id}/documents").status_code == 401
    assert client.post(f"/api/v1/orgs/{org_id}/documents/upload").status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_phase2_documents_db_dedup_versioning_and_rls_rollback():
    """End-to-end DB + RLS verification for upload, dedup, versioning, reprocess, RBAC, and isolation."""
    editor_a = AuthenticatedUser(id=uuid4(), email="doc-editor@example.com", full_name="Doc Editor")
    viewer_a = AuthenticatedUser(id=uuid4(), email="doc-viewer@example.com", full_name="Doc Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email="doc-other@example.com", full_name="Other Org User")

    pdf_v1 = _make_sample_pdf(["Refund Policy v1: Standard refund window is 7 days."])
    pdf_v2 = _make_sample_pdf(["Refund Policy v2: Standard refund window is 14 days."])

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            for u in (editor_a, viewer_a, other_b):
                db.execute(
                    text(
                        "INSERT INTO auth.users (id, email, raw_user_meta_data) "
                        "VALUES (:id, :email, CAST(:meta AS jsonb))"
                    ),
                    {"id": str(u.id), "email": u.email, "meta": f'{{"full_name": "{u.full_name}"}}'},
                )

            def switch_user(u: AuthenticatedUser):
                db.execute(text("SET LOCAL ROLE authenticated"))
                db.execute(text("SELECT set_config('request.jwt.claim.sub', :s, true)"), {"s": str(u.id)})
                db.execute(text("SELECT set_config('request.jwt.claim.email', :e, true)"), {"e": u.email})
                db.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": serialize_jwt_claims(u)})

            # 1. Editor A creates Org A
            switch_user(editor_a)
            org_a = org_service.create_organization(
                db, editor_a, OrgCreateRequest(name="Doc Org A", slug=f"doc-org-{uuid4().hex[:8]}")
            )
            # Add Viewer A to Org A
            db.execute(
                text(
                    "INSERT INTO public.organization_members (org_id, user_id, role) "
                    "VALUES (:org_id, :uid, 'viewer')"
                ),
                {"org_id": str(org_a.id), "uid": str(viewer_a.id)},
            )

            # 2. Upload PDF v1
            up1 = doc_service.upload_document(
                db, editor_a, org_a.id, "refund.pdf", pdf_v1, title="Refund Policy", source_type=DocumentSourceType.policy
            )
            assert up1.duplicate is False
            assert up1.document.status.value == "ready"
            assert up1.version.version_number == 1
            assert up1.version.chunk_count >= 1
            assert up1.job.status.value == "succeeded"

            # 3. Duplicate upload -> no new records
            dup = doc_service.upload_document(db, editor_a, org_a.id, "refund.pdf", pdf_v1)
            assert dup.duplicate is True
            assert dup.duplicate_reason == "identical_document_exists"
            assert dup.document.id == up1.document.id

            # 4. Upload v2 -> historical v1 preserved with valid_until set
            up2 = doc_service.upload_document(
                db, editor_a, org_a.id, "refund-v2.pdf", pdf_v2, document_id=up1.document.id
            )
            assert up2.duplicate is False
            assert up2.version.version_number == 2

            detail = doc_service.get_document_detail(db, editor_a, org_a.id, up1.document.id)
            assert len(detail.versions) == 2
            v1_row = next(v for v in detail.versions if v.version_number == 1)
            v2_row = next(v for v in detail.versions if v.version_number == 2)
            assert v1_row.valid_until is not None
            assert v2_row.valid_until is None

            # 5. Reprocess without creating duplicate docs/versions
            reproc = doc_service.reprocess_document(db, editor_a, org_a.id, up1.document.id)
            assert len(reproc.versions) == 2
            assert len(reproc.jobs) == 3  # v1 upload + v2 upload + reprocess

            # 6. Viewer A can read but cannot upload (403)
            switch_user(viewer_a)
            assert len(doc_service.list_documents(db, viewer_a, org_a.id)) == 1
            with pytest.raises(Exception) as exc_v:
                doc_service.upload_document(db, viewer_a, org_a.id, "hack.txt", b"hello")
            assert "403" in str(exc_v.value)

            # 7. Other Org User B cannot see Org A's documents (404 / empty)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_b:
                doc_service.get_document_detail(db, other_b, org_a.id, up1.document.id)
            assert "404" in str(exc_b.value)
        finally:
            db.close()
            tx.rollback()
