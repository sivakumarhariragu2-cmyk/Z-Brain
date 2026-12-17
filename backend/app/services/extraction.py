import hashlib
import io
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import docx
import fitz  # PyMuPDF

from app.core.config import settings
from app.services.ocr import OCRBatchResult, OCRServiceError, get_ocr_provider

MAX_FILE_BYTES = 25 * 1024 * 1024  # 25 MB

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".jpg", ".jpeg", ".png"}
EXTENSION_TO_MIME = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
}


class DocumentValidationError(ValueError):
    """Raised when uploaded file type, size, or content fails validation."""


@dataclass
class PageSpan:
    page_number: int
    char_start: int
    char_end: int


@dataclass
class ExtractedChunk:
    chunk_index: int
    content: str
    token_count: int
    char_start: int
    char_end: int
    page_number: Optional[int]


@dataclass
class ExtractionResult:
    extracted_text: str
    page_count: int
    chunks: List[ExtractedChunk]
    ocr_metadata: Optional[Dict[str, Any]] = None


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def clean_text(raw: str) -> str:
    text = raw.replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    joined = "\n".join(lines)
    joined = re.sub(r"\n{3,}", "\n\n", joined)
    return joined.strip()


def validate_upload(filename: str, data: bytes, declared_mime: Optional[str] = None) -> Tuple[str, str]:
    """Validate filename extension, size, and magic bytes. Returns (ext, canonical_mime)."""
    if not filename or "." not in filename:
        raise DocumentValidationError("Filename must include a valid extension (.pdf, .docx, .txt, .jpg, .jpeg, .png).")
    ext = "." + filename.rsplit(".", 1)[-1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentValidationError(f"Unsupported file type '{ext}'. Allowed: .pdf, .docx, .txt, .jpg, .jpeg, .png.")

    if not data:
        raise DocumentValidationError("Uploaded file is empty.")
    if len(data) > MAX_FILE_BYTES:
        raise DocumentValidationError(f"File exceeds maximum allowed size of {MAX_FILE_BYTES // (1024 * 1024)} MB.")

    if ext == ".pdf":
        if not data.lstrip().startswith(b"%PDF-"):
            raise DocumentValidationError("File content does not match a valid PDF header.")
    elif ext == ".docx":
        if not data.startswith(b"PK\x03\x04"):
            raise DocumentValidationError("File content does not match a valid DOCX archive.")
    elif ext == ".txt":
        if b"\x00" in data[:4096]:
            raise DocumentValidationError("Binary content is not allowed in .txt files.")
    elif ext in (".jpg", ".jpeg"):
        if not data.startswith(b"\xff\xd8\xff"):
            raise DocumentValidationError("File content does not match a valid JPEG image.")
    elif ext == ".png":
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise DocumentValidationError("File content does not match a valid PNG image.")

    return ext, EXTENSION_TO_MIME[ext]


def _resolve_ocr_method(provider_name: str, is_hybrid_pdf: bool = False) -> str:
    if (provider_name or "").startswith("local_"):
        return "hybrid_pdf_local_ocr" if is_hybrid_pdf else "local_rapidocr_trocr"
    return "hybrid_pdf_ocr" if is_hybrid_pdf else "cloud_vision_ocr"


def _ocr_batch_to_metadata(method: str, batch: OCRBatchResult) -> Dict[str, Any]:
    return {
        "extraction_method": method,
        "ocr_provider": batch.provider,
        "average_confidence": batch.average_confidence,
        "requires_verification": batch.requires_verification,
        "verified_by_human": False,
        "low_confidence_pages": batch.low_confidence_pages,
        "unreadable_pages": batch.unreadable_pages,
        "warnings": batch.warnings,
        "pages": [
            {
                "page_number": p.page_number,
                "confidence": p.confidence,
                "word_count": p.word_count,
                "low_confidence_words": p.low_confidence_words,
                "unreadable": p.unreadable,
                "preprocessing_applied": p.preprocessing_applied,
            }
            for p in batch.pages
        ],
    }


def _extract_pdf(data: bytes) -> Tuple[str, List[PageSpan], int, Optional[Dict[str, Any]]]:
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise DocumentValidationError(f"Unable to parse PDF: {exc}") from exc

    page_texts: Dict[int, str] = {}
    ocr_inputs: List[Tuple[int, bytes]] = []
    page_count = doc.page_count

    try:
        for idx in range(page_count):
            page = doc.load_page(idx)
            cleaned = clean_text(page.get_text("text") or "")
            if len(cleaned) >= settings.OCR_MIN_DIGITAL_CHARS_PER_PAGE:
                page_texts[idx + 1] = cleaned
            else:
                pix = page.get_pixmap(matrix=fitz.Matrix(2.0, 2.0))
                ocr_inputs.append((idx + 1, pix.tobytes("png")))
                if cleaned:
                    page_texts[idx + 1] = cleaned
    finally:
        doc.close()

    ocr_meta: Optional[Dict[str, Any]] = None
    if ocr_inputs:
        if len(ocr_inputs) > settings.OCR_MAX_PAGES:
            raise DocumentValidationError(
                f"Scanned/handwritten PDF has {len(ocr_inputs)} OCR pages, exceeding limit of {settings.OCR_MAX_PAGES}."
            )
        try:
            batch = get_ocr_provider().recognize_pages(ocr_inputs)
        except OCRServiceError as exc:
            raise DocumentValidationError(str(exc)) from exc
        for pr in batch.pages:
            ocr_txt = clean_text(pr.text)
            if ocr_txt:
                page_texts[pr.page_number] = ocr_txt
            elif pr.page_number not in page_texts:
                page_texts[pr.page_number] = f"[UNREADABLE_SCAN_OR_HANDWRITING_PAGE_{pr.page_number}]"
        method = _resolve_ocr_method(batch.provider, is_hybrid_pdf=len(ocr_inputs) < page_count)
        ocr_meta = _ocr_batch_to_metadata(method, batch)

    parts: List[str] = []
    spans: List[PageSpan] = []
    cursor = 0
    for pnum in sorted(page_texts.keys()):
        cleaned = page_texts[pnum]
        if not cleaned:
            continue
        if parts:
            parts.append("\n\n")
            cursor += 2
        start = cursor
        parts.append(cleaned)
        cursor += len(cleaned)
        spans.append(PageSpan(page_number=pnum, char_start=start, char_end=cursor))

    full_text = "".join(parts)
    if not full_text:
        raise DocumentValidationError("No extractable text found in PDF.")
    return full_text, spans, page_count, ocr_meta


def _extract_image(data: bytes) -> Tuple[str, List[PageSpan], int, Dict[str, Any]]:
    try:
        batch = get_ocr_provider().recognize_pages([(1, data)])
    except OCRServiceError as exc:
        raise DocumentValidationError(str(exc)) from exc
    pr = batch.pages[0]
    cleaned = clean_text(pr.text) or "[UNREADABLE_HANDWRITING_OR_IMAGE]"
    spans = [PageSpan(page_number=1, char_start=0, char_end=len(cleaned))]
    return cleaned, spans, 1, _ocr_batch_to_metadata(_resolve_ocr_method(batch.provider), batch)


def _extract_docx(data: bytes) -> Tuple[str, List[PageSpan], int]:
    try:
        document = docx.Document(io.BytesIO(data))
    except Exception as exc:
        raise DocumentValidationError(f"Unable to parse DOCX: {exc}") from exc

    paragraphs: List[str] = []
    for p in document.paragraphs:
        t = clean_text(p.text)
        if t:
            paragraphs.append(t)

    for table in document.tables:
        for row in table.rows:
            row_cells = [clean_text(cell.text) for cell in row.cells]
            row_line = " | ".join(c for c in row_cells if c)
            if row_line:
                paragraphs.append(row_line)

    full_text = "\n\n".join(paragraphs).strip()
    if not full_text:
        raise DocumentValidationError("No extractable text found in DOCX.")
    return full_text, [], 1


def _extract_txt(data: bytes) -> Tuple[str, List[PageSpan], int]:
    try:
        raw = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raw = data.decode("latin-1")
    full_text = clean_text(raw)
    if not full_text:
        raise DocumentValidationError("No extractable text found in TXT file.")
    return full_text, [PageSpan(page_number=1, char_start=0, char_end=len(full_text))], 1


def _resolve_page(char_start: int, spans: List[PageSpan]) -> Optional[int]:
    for sp in spans:
        if sp.char_start <= char_start < sp.char_end:
            return sp.page_number
    return spans[-1].page_number if spans else None


def chunk_text(
    text: str,
    page_spans: List[PageSpan],
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> List[ExtractedChunk]:
    """Split text into overlapping chunks while preserving exact char_start/char_end offsets."""
    if max_chars < 100:
        raise ValueError("max_chars must be at least 100")
    if overlap_chars < 0 or overlap_chars >= max_chars:
        raise ValueError("overlap_chars must be >= 0 and < max_chars")

    n = len(text)
    if n == 0:
        return []

    chunks: List[ExtractedChunk] = []
    start = 0
    idx = 0

    while start < n:
        while start < n and text[start].isspace():
            start += 1
        if start >= n:
            break

        raw_end = min(start + max_chars, n)
        end = raw_end

        if raw_end < n:
            # Prefer breaking on paragraph boundary, then newline, then sentence, then space
            window = text[start:raw_end]
            for sep in ("\n\n", "\n", ". ", " "):
                pos = window.rfind(sep)
                if pos >= max_chars // 3:
                    end = start + pos + (1 if sep == ". " else 0)
                    break

        while end > start and text[end - 1].isspace():
            end -= 1

        if end <= start:
            end = min(start + max_chars, n)

        slice_text = text[start:end]
        if slice_text.strip():
            chunks.append(
                ExtractedChunk(
                    chunk_index=idx,
                    content=slice_text,
                    token_count=max(1, len(slice_text.split())),
                    char_start=start,
                    char_end=end,
                    page_number=_resolve_page(start, page_spans),
                )
            )
            idx += 1

        if end >= n:
            break
        next_start = max(end - overlap_chars, start + 1)
        start = next_start

    return chunks


def extract_and_chunk(
    filename: str,
    data: bytes,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> Tuple[str, ExtractionResult]:
    ext, canonical_mime = validate_upload(filename, data)
    ocr_meta: Optional[Dict[str, Any]] = None
    if ext == ".pdf":
        full_text, spans, page_count, ocr_meta = _extract_pdf(data)
    elif ext == ".docx":
        full_text, spans, page_count = _extract_docx(data)
    elif ext in (".jpg", ".jpeg", ".png"):
        full_text, spans, page_count, ocr_meta = _extract_image(data)
    else:
        full_text, spans, page_count = _extract_txt(data)

    chunks = chunk_text(full_text, spans, max_chars=max_chars, overlap_chars=overlap_chars)
    return canonical_mime, ExtractionResult(
        extracted_text=full_text,
        page_count=page_count,
        chunks=chunks,
        ocr_metadata=ocr_meta,
    )
