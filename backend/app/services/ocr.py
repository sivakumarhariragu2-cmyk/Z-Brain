import base64
import io
import re
import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import httpx
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from app.core.config import settings


class OCRServiceError(RuntimeError):
    """Raised when OCR configuration is missing or an upstream OCR call fails."""


@dataclass
class OCRPageResult:
    page_number: int
    text: str
    confidence: float
    word_count: int
    low_confidence_words: List[str] = field(default_factory=list)
    unreadable: bool = False
    preprocessing_applied: List[str] = field(default_factory=list)
    trocr_lines_used: int = 0


@dataclass
class OCRBatchResult:
    provider: str
    pages: List[OCRPageResult]
    average_confidence: float
    requires_verification: bool
    low_confidence_pages: List[int]
    unreadable_pages: List[int]
    warnings: List[str]


_rapid_lock = threading.Lock()
_rapid_instance: Any = None

_trocr_lock = threading.Lock()
_trocr_cache: Dict[str, Tuple[Any, Any]] = {}


def _get_rapidocr() -> Any:
    global _rapid_instance
    if _rapid_instance is None:
        with _rapid_lock:
            if _rapid_instance is None:
                from rapidocr_onnxruntime import RapidOCR

                _rapid_instance = RapidOCR()
    return _rapid_instance


def _get_trocr(model_name: str) -> Tuple[Any, Any]:
    if model_name not in _trocr_cache:
        with _trocr_lock:
            if model_name not in _trocr_cache:
                from transformers import TrOCRProcessor, VisionEncoderDecoderModel

                processor = TrOCRProcessor.from_pretrained(model_name)
                model = VisionEncoderDecoderModel.from_pretrained(model_name)
                model.eval()
                _trocr_cache[model_name] = (processor, model)
    return _trocr_cache[model_name]


def _levenshtein(seq_a: Sequence[Any], seq_b: Sequence[Any]) -> int:
    if len(seq_a) < len(seq_b):
        return _levenshtein(seq_b, seq_a)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, item_a in enumerate(seq_a):
        curr = [i + 1]
        for j, item_b in enumerate(seq_b):
            ins = prev[j + 1] + 1
            dele = curr[j] + 1
            sub = prev[j] + (0 if item_a == item_b else 1)
            curr.append(min(ins, dele, sub))
        prev = curr
    return prev[-1]


def compute_cer(reference: str, hypothesis: str) -> float:
    """Compute Character Error Rate (CER) = edit_distance(chars) / len(reference)."""
    ref = re.sub(r"\s+", " ", reference.strip())
    hyp = re.sub(r"\s+", " ", hypothesis.strip())
    if not ref:
        return 0.0 if not hyp else 1.0
    return round(_levenshtein(list(ref), list(hyp)) / len(ref), 4)


def compute_wer(reference: str, hypothesis: str) -> float:
    """Compute Word Error Rate (WER) = edit_distance(words) / len(reference_words)."""
    ref_w = reference.strip().split()
    hyp_w = hypothesis.strip().split()
    if not ref_w:
        return 0.0 if not hyp_w else 1.0
    return round(_levenshtein(ref_w, hyp_w) / len(ref_w), 4)


def _estimate_skew_angle(gray_img: Image.Image) -> float:
    """Estimate small skew angle in [-10, 10] degrees via horizontal projection variance."""
    small = gray_img.copy()
    small.thumbnail((400, 400))
    arr = np.asarray(small, dtype=np.float32)
    inv = 255.0 - arr
    best_angle = 0.0
    best_score = -1.0
    for angle in range(-10, 11, 2):
        rot = Image.fromarray(inv.astype(np.uint8)).rotate(angle, resample=Image.BILINEAR, fillcolor=0)
        row_sums = np.asarray(rot, dtype=np.float32).sum(axis=1)
        score = float(np.var(row_sums))
        if score > best_score:
            best_score = score
            best_angle = float(angle)
    return best_angle


def preprocess_image_bytes(image_bytes: bytes) -> Tuple[bytes, List[str]]:
    """In-memory image preprocessing: upscale low-res, deskew, contrast enhance, denoise."""
    applied: List[str] = []
    try:
        img = Image.open(io.BytesIO(image_bytes))
        img = ImageOps.exif_transpose(img)
    except Exception as exc:
        raise OCRServiceError(f"Unable to decode image for OCR: {exc}") from exc

    gray = img.convert("L")
    w, h = gray.size
    upscaled = False
    if min(w, h) < 1000 and max(w, h) < 2400:
        scale = min(2.0, 1400.0 / max(1, min(w, h)))
        if scale > 1.15:
            gray = gray.resize((int(w * scale), int(h * scale)), Image.Resampling.LANCZOS)
            applied.append("resolution_upscale")
            upscaled = True

    angle = _estimate_skew_angle(gray)
    if abs(angle) >= 2.0:
        gray = gray.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        applied.append(f"deskew({angle:+.0f}deg)")

    gray = ImageOps.autocontrast(gray, cutoff=1)
    applied.append("contrast_enhancement")

    # Skip MedianFilter on upscaled low-res/compressed images so thin handwritten strokes aren't eroded
    if not upscaled:
        gray = gray.filter(ImageFilter.MedianFilter(size=3))
        applied.append("noise_reduction")
    else:
        applied.append("stroke_preserving_skip_median")

    gray = ImageEnhance.Sharpness(gray).enhance(1.15 if upscaled else 1.25)

    out_buf = io.BytesIO()
    gray.save(out_buf, format="PNG")
    return out_buf.getvalue(), applied


def _run_trocr_line(crop_rgb: Image.Image, model_name: str) -> Tuple[str, float]:
    import torch

    processor, model = _get_trocr(model_name)
    pixel_values = processor(images=crop_rgb, return_tensors="pt").pixel_values
    with torch.no_grad():
        outputs = model.generate(
            pixel_values,
            max_new_tokens=96,
            output_scores=True,
            return_dict_in_generate=True,
        )
    text = processor.batch_decode(outputs.sequences, skip_special_tokens=True)[0].strip()
    conf = 0.70 if text else 0.0
    if outputs.scores:
        transition_scores = model.compute_transition_scores(
            outputs.sequences, outputs.scores, normalize_logits=True
        )
        probs = torch.exp(transition_scores[0])
        valid = probs[torch.isfinite(probs)]
        if valid.numel() > 0:
            conf = round(float(valid.mean().item()), 3)
    return text, min(max(conf, 0.0), 1.0)


def _merge_line_boxes(result: List[Any]) -> List[Dict[str, Any]]:
    """Group horizontally adjacent RapidOCR boxes sharing a baseline into complete text lines."""
    items: List[Dict[str, Any]] = []
    for box, r_text, r_conf in result:
        xs = [float(pt[0]) for pt in box]
        ys = [float(pt[1]) for pt in box]
        x1, y1, x2, y2 = min(xs), min(ys), max(xs), max(ys)
        h = max(1.0, y2 - y1)
        items.append(
            {
                "x1": x1,
                "y1": y1,
                "x2": x2,
                "y2": y2,
                "yc": (y1 + y2) / 2.0,
                "h": h,
                "text": (r_text or "").strip(),
                "conf": float(r_conf) if r_conf is not None else 0.0,
            }
        )

    items.sort(key=lambda b: (b["yc"], b["x1"]))
    lines: List[List[Dict[str, Any]]] = []
    for item in items:
        placed = False
        for line in lines:
            line_yc = sum(b["yc"] for b in line) / len(line)
            line_h = sum(b["h"] for b in line) / len(line)
            tol = 0.6 * max(line_h, item["h"])
            if abs(item["yc"] - line_yc) <= tol:
                line.append(item)
                placed = True
                break
        if not placed:
            lines.append([item])

    merged: List[Dict[str, Any]] = []
    for line in lines:
        line.sort(key=lambda b: b["x1"])
        joined_text = " ".join(b["text"] for b in line if b["text"]).strip()
        confs = [b["conf"] for b in line]
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        min_conf = min(confs) if confs else 0.0
        merged.append(
            {
                "x1": min(b["x1"] for b in line),
                "y1": min(b["y1"] for b in line),
                "x2": max(b["x2"] for b in line),
                "y2": max(b["y2"] for b in line),
                "text": joined_text,
                "avg_conf": avg_conf,
                "min_conf": min_conf,
            }
        )
    merged.sort(key=lambda m: (m["y1"], m["x1"]))
    return merged


def _crop_line_with_padding(
    pil_rgb: Image.Image, x1: float, y1: float, x2: float, y2: float
) -> Optional[Image.Image]:
    w_img, h_img = pil_rgb.size
    line_h = max(1.0, y2 - y1)
    pad_y = max(8, int(line_h * 0.15))
    pad_x = max(10, int(line_h * 0.25))
    cx1 = max(0, int(x1) - pad_x)
    cy1 = max(0, int(y1) - pad_y)
    cx2 = min(w_img, int(x2) + pad_x)
    cy2 = min(h_img, int(y2) + pad_y)
    if cx2 <= cx1 + 4 or cy2 <= cy1 + 4:
        return None
    return pil_rgb.crop((cx1, cy1, cx2, cy2))


class LocalHybridOCRProvider:
    """Zero-cost local CPU OCR: RapidOCR (ONNX) line detection + Microsoft TrOCR Small for handwritten lines."""

    def __init__(
        self,
        trocr_model_name: str = "microsoft/trocr-small-handwritten",
        low_conf_threshold: float = 0.75,
        handwriting_line_threshold: float = 0.85,
    ):
        self.trocr_model_name = trocr_model_name
        self.low_conf_threshold = low_conf_threshold
        self.handwriting_line_threshold = handwriting_line_threshold

    def recognize_pages(
        self, pages: List[Tuple[int, bytes]], force_handwriting: bool = False
    ) -> OCRBatchResult:
        rapid = _get_rapidocr()
        page_results: List[OCRPageResult] = []

        for page_num, raw_bytes in pages:
            proc_bytes, ops = preprocess_image_bytes(raw_bytes)
            pil_rgb = Image.open(io.BytesIO(proc_bytes)).convert("RGB")
            arr = np.asarray(pil_rgb)

            result, _ = rapid(arr)
            lines_out: List[str] = []
            confs: List[float] = []
            low_words: List[str] = []
            trocr_used = 0

            if result:
                merged_lines = _merge_line_boxes(result)
                for ml in merged_lines:
                    r_text = ml["text"]
                    r_conf_val = ml["avg_conf"]
                    chosen_text = r_text
                    chosen_conf = r_conf_val

                    if (
                        force_handwriting
                        or ml["min_conf"] < self.handwriting_line_threshold
                        or r_conf_val < self.handwriting_line_threshold
                        or not r_text
                    ):
                        crop = _crop_line_with_padding(
                            pil_rgb, ml["x1"], ml["y1"], ml["x2"], ml["y2"]
                        )
                        if crop is not None:
                            t_text, raw_t_conf = _run_trocr_line(crop, self.trocr_model_name)
                            trocr_used += 1
                            calibrated_t_conf = round(
                                min(raw_t_conf, 0.78 if r_conf_val < 0.75 else 0.85), 3
                            )
                            if t_text and (
                                force_handwriting
                                or r_conf_val < self.low_conf_threshold
                                or calibrated_t_conf >= r_conf_val
                            ):
                                chosen_text = t_text
                                chosen_conf = calibrated_t_conf

                    if chosen_text:
                        lines_out.append(chosen_text)
                        confs.append(chosen_conf)
                        if chosen_conf < self.low_conf_threshold:
                            low_words.extend(chosen_text.split()[:6])
            else:
                gray_arr = np.asarray(pil_rgb.convert("L"))
                dark_ratio = float((gray_arr < 200).mean())
                if dark_ratio > 0.005:
                    t_text, raw_t_conf = _run_trocr_line(pil_rgb, self.trocr_model_name)
                    trocr_used += 1
                    calibrated_t_conf = round(min(raw_t_conf, 0.72), 3)
                    if t_text:
                        lines_out.append(t_text)
                        confs.append(calibrated_t_conf)
                        low_words.extend(t_text.split()[:6])

            full_text = "\n".join(lines_out).strip()
            avg_conf = round(sum(confs) / len(confs), 3) if confs else 0.0
            unreadable = (not full_text) or (avg_conf < 0.45)
            page_results.append(
                OCRPageResult(
                    page_number=page_num,
                    text=full_text,
                    confidence=avg_conf,
                    word_count=len(full_text.split()),
                    low_confidence_words=low_words[:25],
                    unreadable=unreadable,
                    preprocessing_applied=ops,
                    trocr_lines_used=trocr_used,
                )
            )

        if not page_results:
            raise OCRServiceError("Local OCR returned no page results.")

        avg_all = round(sum(p.confidence for p in page_results) / len(page_results), 3)
        low_pages = [p.page_number for p in page_results if p.confidence < self.low_conf_threshold]
        unreadable_pages = [p.page_number for p in page_results if p.unreadable]
        total_low_words = sum(len(p.low_confidence_words) for p in page_results)
        trocr_any = any(p.trocr_lines_used > 0 for p in page_results)
        requires_verif = bool(
            trocr_any
            or total_low_words >= 3
            or avg_all < self.low_conf_threshold
            or low_pages
            or unreadable_pages
        )

        warnings: List[str] = []
        if unreadable_pages:
            warnings.append(
                f"Page(s) {unreadable_pages} contain unreadable or blank scan/handwriting."
            )
        if trocr_any:
            warnings.append(
                "Handwritten text recognized via TrOCR; human verification is required before claim extraction."
            )
        if total_low_words >= 3 or low_pages:
            warnings.append(
                f"Detected {total_low_words} low-confidence word(s) / low-confidence page(s) {low_pages}; verify text before claim extraction."
            )

        return OCRBatchResult(
            provider=f"local_rapidocr+{self.trocr_model_name}",
            pages=page_results,
            average_confidence=avg_all,
            requires_verification=requires_verif,
            low_confidence_pages=low_pages,
            unreadable_pages=unreadable_pages,
            warnings=warnings,
        )


class GoogleCloudVisionOCRProvider:
    """Optional Google Cloud Vision DOCUMENT_TEXT_DETECTION REST client (disabled by default)."""

    def __init__(self, api_key: str, low_conf_threshold: float = 0.75):
        self.api_key = (api_key or "").strip()
        self.low_conf_threshold = low_conf_threshold
        self.endpoint = "https://vision.googleapis.com/v1/images:annotate"

    def _redact(self, msg: str) -> str:
        if self.api_key:
            msg = msg.replace(self.api_key, "[REDACTED]")
        return re.sub(r"([?&]key=)[^&\s'\"]+", r"\1[REDACTED]", msg)

    def recognize_pages(self, pages: List[Tuple[int, bytes]]) -> OCRBatchResult:
        if not self.api_key:
            raise OCRServiceError(
                "GOOGLE_CLOUD_VISION_API_KEY is required when OCR_PROVIDER=google_vision."
            )

        page_results: List[OCRPageResult] = []
        batch_size = 8
        for start in range(0, len(pages), batch_size):
            chunk = pages[start : start + batch_size]
            preprocessed: List[Tuple[int, bytes, List[str]]] = []
            req_items: List[Dict[str, Any]] = []
            for page_num, raw_bytes in chunk:
                proc_bytes, ops = preprocess_image_bytes(raw_bytes)
                preprocessed.append((page_num, proc_bytes, ops))
                req_items.append(
                    {
                        "image": {"content": base64.b64encode(proc_bytes).decode("ascii")},
                        "features": [{"type": "DOCUMENT_TEXT_DETECTION"}],
                    }
                )

            try:
                resp = httpx.post(
                    self.endpoint,
                    params={"key": self.api_key},
                    json={"requests": req_items},
                    timeout=60.0,
                )
                if resp.status_code in (429, 503):
                    time.sleep(2.0)
                    resp = httpx.post(
                        self.endpoint,
                        params={"key": self.api_key},
                        json={"requests": req_items},
                        timeout=60.0,
                    )
                resp.raise_for_status()
            except httpx.HTTPError as exc:
                raise OCRServiceError(
                    f"Google Cloud Vision OCR request failed: {self._redact(str(exc))}"
                ) from exc

            responses = resp.json().get("responses", [])
            for (page_num, _pb, ops), item in zip(preprocessed, responses):
                if item.get("error"):
                    page_results.append(
                        OCRPageResult(
                            page_number=page_num,
                            text="",
                            confidence=0.0,
                            word_count=0,
                            unreadable=True,
                            preprocessing_applied=ops,
                        )
                    )
                    continue

                full_ann = item.get("fullTextAnnotation") or {}
                raw_text = (full_ann.get("text") or "").strip()
                word_confs: List[float] = []
                low_words: List[str] = []

                for p in full_ann.get("pages", []):
                    for block in p.get("blocks", []):
                        for para in block.get("paragraphs", []):
                            for word in para.get("words", []):
                                conf = word.get("confidence")
                                w_text = "".join(s.get("text", "") for s in word.get("symbols", []))
                                if conf is not None:
                                    c_val = float(conf)
                                    word_confs.append(c_val)
                                    if c_val < self.low_conf_threshold and w_text:
                                        low_words.append(w_text)

                avg_conf = round(sum(word_confs) / len(word_confs), 3) if word_confs else (0.70 if raw_text else 0.0)
                unreadable = (not raw_text) or (avg_conf < 0.45)
                page_results.append(
                    OCRPageResult(
                        page_number=page_num,
                        text=raw_text,
                        confidence=avg_conf,
                        word_count=len(word_confs) if word_confs else len(raw_text.split()),
                        low_confidence_words=low_words[:25],
                        unreadable=unreadable,
                        preprocessing_applied=ops,
                    )
                )

        if not page_results:
            raise OCRServiceError("OCR returned no page results.")

        avg_all = round(sum(p.confidence for p in page_results) / len(page_results), 3)
        low_pages = [p.page_number for p in page_results if p.confidence < self.low_conf_threshold]
        unreadable_pages = [p.page_number for p in page_results if p.unreadable]
        requires_verif = bool(low_pages or unreadable_pages or avg_all < self.low_conf_threshold)

        warnings: List[str] = []
        if unreadable_pages:
            warnings.append(
                f"Page(s) {unreadable_pages} contain unreadable or severely degraded handwriting/scan."
            )
        if low_pages:
            warnings.append(
                f"Page(s) {low_pages} scored below confidence threshold {self.low_conf_threshold:.2f}; human review required before claim extraction."
            )

        return OCRBatchResult(
            provider="google_cloud_vision_document_text_detection",
            pages=page_results,
            average_confidence=avg_all,
            requires_verification=requires_verif,
            low_confidence_pages=low_pages,
            unreadable_pages=unreadable_pages,
            warnings=warnings,
        )


def get_ocr_provider() -> Any:
    provider = (settings.OCR_PROVIDER or "local").strip().lower()
    if provider == "local":
        return LocalHybridOCRProvider(
            trocr_model_name=settings.TROCR_MODEL_NAME,
            low_conf_threshold=settings.OCR_LOW_CONFIDENCE_THRESHOLD,
            handwriting_line_threshold=settings.OCR_HANDWRITING_LINE_THRESHOLD,
        )
    if provider == "google_vision":
        return GoogleCloudVisionOCRProvider(
            api_key=settings.GOOGLE_CLOUD_VISION_API_KEY,
            low_conf_threshold=settings.OCR_LOW_CONFIDENCE_THRESHOLD,
        )
    raise OCRServiceError(f"Unsupported OCR_PROVIDER '{settings.OCR_PROVIDER}'. Use 'local' or 'google_vision'.")
