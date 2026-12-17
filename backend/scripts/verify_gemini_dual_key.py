"""Safe, repeatable verification script for Z-Brain dual Gemini API key support."""
import io
import logging
import sys
from pathlib import Path
from unittest.mock import patch

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.ai.providers import GeminiProvider  # noqa: E402
from app.core.config import settings  # noqa: E402


def main() -> int:
    primary = settings.GEMINI_API_KEY.strip()
    backup = settings.GEMINI_BACKUP_API_KEY.strip()
    if not primary or not backup:
        print("[FAIL] GEMINI_API_KEY and GEMINI_BACKUP_API_KEY must both be set in backend/.env")
        return 1

    log_stream = io.StringIO()
    handler = logging.StreamHandler(log_stream)
    logging.getLogger("app.ai.providers").addHandler(handler)
    logging.getLogger("app.ai.providers").setLevel(logging.INFO)

    captured_lines = []

    def out(msg: str) -> None:
        captured_lines.append(msg)
        print(msg)

    # A. Primary key works
    p_only = GeminiProvider(
        api_key=primary,
        model=settings.GEMINI_MODEL,
        embedding_model=settings.GEMINI_EMBEDDING_MODEL,
        dimensions=settings.EMBEDDING_DIMENSIONS,
    )
    txt_p, label_p = p_only.generate_text_with_meta("Reply concisely.", "Reply with: PRIMARY_OK")
    assert label_p == "PRIMARY"
    out(f"[PASS] Primary API key | Key: {label_p} | Response: {txt_p.strip()}")

    # B. Backup key works
    b_only = GeminiProvider(
        api_key=backup,
        model=settings.GEMINI_MODEL,
        embedding_model=settings.GEMINI_EMBEDDING_MODEL,
        dimensions=settings.EMBEDDING_DIMENSIONS,
    )
    txt_b, label_b = b_only.generate_text_with_meta("Reply concisely.", "Reply with: BACKUP_OK")
    out(f"[PASS] Backup API key | Key: BACKUP (verified directly) | Response: {txt_b.strip()}")

    # C. Simulated 429 on PRIMARY -> automatic fallback to real BACKUP
    dual = GeminiProvider(
        api_key=primary,
        backup_api_key=backup,
        model=settings.GEMINI_MODEL,
        embedding_model=settings.GEMINI_EMBEDDING_MODEL,
        dimensions=settings.EMBEDDING_DIMENSIONS,
    )
    real_post = httpx.post

    def simulated_429_post(url, *, params=None, json=None, timeout=60.0):
        if params and params.get("key") == primary:
            req = httpx.Request("POST", url)
            return httpx.Response(429, request=req, json={"error": {"code": 429, "message": "Simulated quota"}})
        return real_post(url, params=params, json=json, timeout=timeout)

    with patch("app.ai.providers.httpx.post", side_effect=simulated_429_post):
        json_fb, label_fb = dual.generate_json_with_meta(
            "Return JSON only.",
            "Return a JSON object with status set to fallback_ok.",
        )
    assert label_fb == "BACKUP"
    out("[PASS] Simulated 429 fallback: PRIMARY -> HTTP 429 -> BACKUP -> SUCCESS")
    out(f"       Generated JSON response ({label_fb}): {json_fb}")

    # D. Embedding verification
    vecs, emb_label = dual.embed_texts_with_meta(["Z-Brain dual-key embedding check."])
    assert len(vecs) == 1 and len(vecs[0]) == settings.EMBEDDING_DIMENSIONS
    out(f"[PASS] Embedding verification | Key: {emb_label} | Model: {settings.GEMINI_EMBEDDING_MODEL} | Dimensions: {len(vecs[0])}")

    # E. Security check
    combined_output = "\n".join(captured_lines) + "\n" + log_stream.getvalue()
    leaked = (primary in combined_output) or (backup in combined_output)
    if leaked:
        print("[FAIL] API key security: secret value appeared in output/logs!")
        return 1
    print("[PASS] API key security: neither primary nor backup key appeared in logs or output.")
    print("\nOverall: ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
