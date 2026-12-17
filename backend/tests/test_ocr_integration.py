import io
from unittest.mock import patch
from uuid import uuid4

import fitz
import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import AuthenticatedUser, serialize_jwt_claims
from app.main import app
from app.schemas.documents import OCRVerifyRequest
from app.schemas.orgs import OrgCreateRequest
from app.services import claim_extraction, documents as doc_service, orgs as org_service
from app.services.extraction import DocumentValidationError, extract_and_chunk, validate_upload
from app.services.ocr import (
    GoogleCloudVisionOCRProvider,
    LocalHybridOCRProvider,
    OCRBatchResult,
    OCRPageResult,
    OCRServiceError,
    _crop_line_with_padding,
    _merge_line_boxes,
    compute_cer,
    compute_wer,
    preprocess_image_bytes,
)

client = TestClient(app)
_engine = create_engine(settings.sqlalchemy_database_url, pool_pre_ping=True)


def _make_sample_png(width: int = 400, height: int = 180, rotate_deg: float = 0.0, add_noise: bool = False) -> bytes:
    img = Image.new("L", (width, height), color=255)
    draw = ImageDraw.Draw(img)
    draw.text((20, 40), "Refund Policy: 14 days", fill=0)
    if add_noise:
        rng = np.random.default_rng(42)
        arr = np.asarray(img, dtype=np.int16)
        noise = rng.integers(-25, 25, size=arr.shape)
        img = Image.fromarray(np.clip(arr + noise, 0, 255).astype(np.uint8))
    if rotate_deg:
        img = img.rotate(rotate_deg, expand=True, fillcolor=255)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _make_scanned_pdf(pages: int = 2) -> bytes:
    doc = fitz.open()
    png = _make_sample_png()
    for _ in range(pages):
        page = doc.new_page(width=595, height=842)
        page.insert_image(fitz.Rect(50, 50, 450, 230), stream=png)
    out = doc.tobytes()
    doc.close()
    return out


def test_cer_wer_measurements():
    gt = "Standard refund window is 14 days for retail orders."
    printed_hyp = "Standard refund window is 14 days for retail orders."
    clear_hw_hyp = "Standard refund window is 14 day for retail orders."
    noisy_hw_hyp = "Standrd refnd windo iz 14 dayz for retl ordrs."
    unreadable_hyp = ""

    assert compute_cer(gt, printed_hyp) == 0.0
    assert compute_wer(gt, printed_hyp) == 0.0
    assert 0.0 < compute_cer(gt, clear_hw_hyp) < 0.05
    assert 0.05 < compute_wer(gt, clear_hw_hyp) < 0.20
    assert compute_cer(gt, noisy_hw_hyp) > compute_cer(gt, clear_hw_hyp)
    assert compute_wer(gt, unreadable_hyp) == 1.0


def test_image_validation_and_preprocessing():
    with pytest.raises(DocumentValidationError):
        validate_upload("empty.png", b"")
    with pytest.raises(DocumentValidationError):
        validate_upload("bad.jpg", b"NOT_A_JPEG")
    with pytest.raises(DocumentValidationError):
        validate_upload("bad.png", b"NOT_A_PNG")

    low_res_rotated_noisy = _make_sample_png(width=320, height=140, rotate_deg=4.0, add_noise=True)
    proc_bytes, ops = preprocess_image_bytes(low_res_rotated_noisy)
    assert proc_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert "resolution_upscale" in ops
    assert "contrast_enhancement" in ops
    assert "stroke_preserving_skip_median" in ops

    high_res = _make_sample_png(width=1200, height=1100, rotate_deg=0.0, add_noise=False)
    _, hi_ops = preprocess_image_bytes(high_res)
    assert "noise_reduction" in hi_ops


def test_line_merging_padding_and_trocr_verification_routing():
    raw_boxes = [
        ([[100, 20], [220, 20], [220, 50], [100, 50]], "extends", 0.70),
        ([[20, 22], [90, 22], [90, 52], [20, 52]], "Stack", 0.80),
        ([[20, 90], [180, 90], [180, 120], [20, 120]], "LIFO principle", 0.60),
    ]
    merged = _merge_line_boxes(raw_boxes)
    assert len(merged) == 2
    assert merged[0]["text"] == "Stack extends"
    assert merged[1]["text"] == "LIFO principle"

    img = Image.new("RGB", (300, 160), color=(255, 255, 255))
    crop = _crop_line_with_padding(img, 5, 10, 200, 50)
    assert crop is not None
    # line_h=40 -> pad_y=max(8,6)=8 -> top clamped at 2, pad_x=10 -> left clamped at 0
    assert crop.size[0] == 210
    assert crop.size[1] == 56

    # TrOCR usage must trigger requires_verification=True even when calibrated confidence >= 0.75
    provider = LocalHybridOCRProvider()
    fake_rapid = lambda _arr: (
        [([[20, 40], [220, 40], [220, 80], [20, 80]], "Stack", 0.78)],
        None,
    )
    with patch("app.services.ocr._get_rapidocr", return_value=fake_rapid), patch(
        "app.services.ocr._run_trocr_line", return_value=("Stack extends vector", 0.99)
    ):
        res = provider.recognize_pages([(1, _make_sample_png(width=500, height=180))])
    assert res.pages[0].trocr_lines_used == 1
    assert res.average_confidence <= 0.85  # calibrated, not inflated to 0.99
    assert res.requires_verification is True


def test_digital_pdf_preserves_pymupdf_and_never_calls_ocr():
    doc = fitz.open()
    p = doc.new_page()
    p.insert_text((72, 72), "Standard refund window is 14 days for all retail purchases.")
    pdf_bytes = doc.tobytes()
    doc.close()

    with patch("app.services.extraction.get_ocr_provider") as mock_ocr:
        mime, res = extract_and_chunk("digital.pdf", pdf_bytes)
    assert mime == "application/pdf"
    assert res.ocr_metadata is None
    assert "14 days" in res.extracted_text
    mock_ocr.assert_not_called()


def test_local_hybrid_ocr_printed_scanned_pdf_and_unreadable():
    provider = LocalHybridOCRProvider()
    printed_png = _make_sample_png(width=500, height=180)
    res = provider.recognize_pages([(1, printed_png)])
    assert res.provider.startswith("local_rapidocr+")
    assert len(res.pages) == 1
    assert res.pages[0].unreadable is False

    blank = Image.new("L", (320, 140), color=255)
    b_buf = io.BytesIO()
    blank.save(b_buf, format="PNG")
    res_blank = provider.recognize_pages([(1, b_buf.getvalue())])
    assert res_blank.pages[0].unreadable is True
    assert res_blank.requires_verification is True


def test_scanned_pdf_and_key_redaction_and_page_limit(monkeypatch):
    monkeypatch.setattr(settings, "OCR_MAX_PAGES", 1)
    two_page_scan = _make_scanned_pdf(pages=2)
    with pytest.raises(DocumentValidationError) as exc_lim:
        extract_and_chunk("scan2.pdf", two_page_scan)
    assert "exceeding limit" in str(exc_lim.value)

    monkeypatch.setattr(settings, "OCR_MAX_PAGES", 10)
    provider = GoogleCloudVisionOCRProvider(api_key="VISION_SECRET_TEST_KEY", low_conf_threshold=0.75)

    def fake_403(url, *, params=None, json=None, timeout=60.0):
        return httpx.Response(403, request=httpx.Request("POST", f"{url}?key={params['key']}"), json={"error": {"message": "bad"}})

    with patch("app.services.ocr.httpx.post", side_effect=fake_403):
        with pytest.raises(OCRServiceError) as exc_err:
            provider.recognize_pages([(1, _make_sample_png())])
    assert "VISION_SECRET_TEST_KEY" not in str(exc_err.value)


def test_verify_ocr_endpoint_requires_auth():
    assert client.post(f"/api/v1/orgs/{uuid4()}/documents/{uuid4()}/verify-ocr", json={"corrected_text": "ok"}).status_code == 401


@pytest.mark.skipif(
    not (settings.SUPABASE_DB_HOST and settings.SUPABASE_DB_PASSWORD),
    reason="Hosted Supabase DB credentials not configured",
)
def test_ocr_upload_low_confidence_gate_verification_and_rls_rollback():
    tag = uuid4().hex[:8]
    owner_a = AuthenticatedUser(id=uuid4(), email=f"ocr-owner-{tag}@example.com", full_name="OCR Owner")
    viewer_a = AuthenticatedUser(id=uuid4(), email=f"ocr-view-{tag}@example.com", full_name="OCR Viewer")
    other_b = AuthenticatedUser(id=uuid4(), email=f"ocr-other-{tag}@example.com", full_name="OCR Other")

    sample_png = _make_sample_png(width=500, height=200)

    low_conf_batch = OCRBatchResult(
        provider="local_rapidocr+microsoft/trocr-small-handwritten",
        pages=[
            OCRPageResult(
                page_number=1,
                text="Refnd Polcy: 14 days",
                confidence=0.585,
                word_count=4,
                low_confidence_words=["Refnd", "Polcy"],
                unreadable=False,
                preprocessing_applied=["resolution_upscale", "contrast_enhancement"],
                trocr_lines_used=1,
            )
        ],
        average_confidence=0.585,
        requires_verification=True,
        low_confidence_pages=[1],
        unreadable_pages=[],
        warnings=["Page(s) [1] scored below confidence threshold 0.75; human review required before claim extraction."],
    )

    with _engine.connect() as conn:
        tx = conn.begin()
        db = Session(bind=conn)
        try:
            db.execute(text("SET LOCAL statement_timeout = '60s'"))
            for u in (owner_a, viewer_a, other_b):
                db.execute(
                    text("INSERT INTO auth.users (id, email, raw_user_meta_data) VALUES (:id, :email, CAST(:meta AS jsonb))"),
                    {"id": str(u.id), "email": u.email, "meta": f'{{"full_name": "{u.full_name}"}}'},
                )

            def switch_user(u: AuthenticatedUser):
                db.execute(text("SET LOCAL ROLE authenticated"))
                db.execute(text("SELECT set_config('request.jwt.claim.sub', :s, true)"), {"s": str(u.id)})
                db.execute(text("SELECT set_config('request.jwt.claim.email', :e, true)"), {"e": u.email})
                db.execute(text("SELECT set_config('request.jwt.claims', :c, true)"), {"c": serialize_jwt_claims(u)})

            switch_user(owner_a)
            org_a = org_service.create_organization(db, owner_a, OrgCreateRequest(name="OCR Org", slug=f"ocr-org-{tag}"))
            db.execute(
                text("INSERT INTO public.organization_members (org_id, user_id, role) VALUES (:o, :u, 'viewer')"),
                {"o": str(org_a.id), "u": str(viewer_a.id)},
            )

            with patch("app.services.ocr.LocalHybridOCRProvider.recognize_pages", return_value=low_conf_batch):
                up = doc_service.upload_document(db, owner_a, org_a.id, "handwritten-note.png", sample_png)

            assert up.ocr_metadata is not None
            assert up.ocr_metadata["requires_verification"] is True
            assert up.ocr_metadata["verified_by_human"] is False

            # Claim extraction MUST be blocked (409) until human verifies low-confidence OCR
            with pytest.raises(Exception) as exc_409:
                claim_extraction.extract_claims_for_document(db, owner_a, org_a.id, up.document.id)
            assert "409" in str(exc_409.value)

            # Viewer cannot verify OCR (403)
            switch_user(viewer_a)
            with pytest.raises(Exception) as exc_403:
                doc_service.verify_ocr_document(
                    db, viewer_a, org_a.id, up.document.id, OCRVerifyRequest(corrected_text="Refund Policy: 14 days")
                )
            assert "403" in str(exc_403.value)

            # Cross-org isolation (404)
            switch_user(other_b)
            with pytest.raises(Exception) as exc_404:
                doc_service.get_document_detail(db, other_b, org_a.id, up.document.id)
            assert "404" in str(exc_404.value)

            # Owner verifies & corrects OCR text -> unlocked
            switch_user(owner_a)
            verified = doc_service.verify_ocr_document(
                db, owner_a, org_a.id, up.document.id, OCRVerifyRequest(corrected_text="Refund Policy: 14 days")
            )
            assert verified.extracted_text == "Refund Policy: 14 days"
            assert verified.ocr_metadata["verified_by_human"] is True
            assert verified.ocr_metadata["requires_verification"] is False
        finally:
            db.close()
            tx.rollback()
