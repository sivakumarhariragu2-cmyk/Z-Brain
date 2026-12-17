from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import httpx
import pytest

from app.ai.providers import AIProviderError, GeminiProvider
from app.core.config import settings


def _resp(status_code: int, url: str, body: dict) -> httpx.Response:
    return httpx.Response(status_code, request=httpx.Request("POST", url), json=body)


def test_429_fallback_for_text_json_and_embeddings():
    provider = GeminiProvider(
        api_key="PRIMARY_SECRET_KEY",
        backup_api_key="BACKUP_SECRET_KEY",
        model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        dimensions=3,
    )
    calls = []

    def fake_post(url, *, params=None, json=None, timeout=60.0):
        k = params["key"]
        calls.append((url, k))
        if k == "PRIMARY_SECRET_KEY":
            return _resp(429, url, {"error": {"code": 429}})
        if "batchEmbedContents" in url:
            return _resp(200, url, {"embeddings": [{"values": [1.0, 0.0, 0.0]}]})
        if json.get("generationConfig", {}).get("responseMimeType") == "application/json":
            return _resp(200, url, {"candidates": [{"content": {"parts": [{"text": "{\"ok\": true}"}]}}]})
        return _resp(200, url, {"candidates": [{"content": {"parts": [{"text": "hello"}]}}]})

    with patch("app.ai.providers.httpx.post", side_effect=fake_post):
        txt, l1 = provider.generate_text_with_meta("sys", "usr")
        js, l2 = provider.generate_json_with_meta("sys", "usr")
        embs, l3 = provider.embed_texts_with_meta(["test"])

    assert txt == "hello" and l1 == "BACKUP"
    assert js == {"ok": True} and l2 == "BACKUP"
    assert len(embs) == 1 and len(embs[0]) == 3 and l3 == "BACKUP"
    assert len(calls) == 6


def test_503_and_transport_error_fallback_to_backup():
    provider = GeminiProvider(
        api_key="PRIMARY_SECRET_KEY",
        backup_api_key="BACKUP_SECRET_KEY",
        model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        dimensions=3,
    )

    def fake_503(url, *, params=None, json=None, timeout=60.0):
        if params["key"] == "PRIMARY_SECRET_KEY":
            return _resp(503, url, {"error": {"code": 503}})
        return _resp(200, url, {"candidates": [{"content": {"parts": [{"text": "ok-503"}]}}]})

    with patch("app.ai.providers.time.sleep"), patch("app.ai.providers.httpx.post", side_effect=fake_503):
        txt, label = provider.generate_text_with_meta("sys", "usr")
    assert txt == "ok-503" and label == "BACKUP"

    def fake_timeout(url, *, params=None, json=None, timeout=60.0):
        if params["key"] == "PRIMARY_SECRET_KEY":
            raise httpx.ReadTimeout("timeout")
        return _resp(200, url, {"candidates": [{"content": {"parts": [{"text": "ok-net"}]}}]})

    with patch("app.ai.providers.httpx.post", side_effect=fake_timeout):
        txt2, label2 = provider.generate_text_with_meta("sys", "usr")
    assert txt2 == "ok-net" and label2 == "BACKUP"


def test_non_retryable_4xx_does_not_fallback_and_redacts_secrets():
    provider = GeminiProvider(
        api_key="PRIMARY_SECRET_KEY",
        backup_api_key="BACKUP_SECRET_KEY",
        model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        dimensions=3,
    )
    keys_seen = []

    def fake_403(url, *, params=None, json=None, timeout=60.0):
        keys_seen.append(params["key"])
        return _resp(403, f"{url}?key={params['key']}", {"error": {"code": 403}})

    with patch("app.ai.providers.httpx.post", side_effect=fake_403):
        with pytest.raises(AIProviderError) as exc:
            provider.generate_json("sys", "usr")

    assert keys_seen == ["PRIMARY_SECRET_KEY"]
    assert "PRIMARY_SECRET_KEY" not in str(exc.value)
    assert "BACKUP_SECRET_KEY" not in str(exc.value)


def test_both_keys_failing_raises_redacted_error():
    provider = GeminiProvider(
        api_key="PRIMARY_SECRET_KEY",
        backup_api_key="BACKUP_SECRET_KEY",
        model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        dimensions=3,
    )

    def fake_both_429(url, *, params=None, json=None, timeout=60.0):
        return _resp(429, f"{url}?key={params['key']}", {"error": {"code": 429}})

    with patch("app.ai.providers.httpx.post", side_effect=fake_both_429):
        with pytest.raises(AIProviderError) as exc:
            provider.generate_json("sys", "usr")

    assert "PRIMARY_SECRET_KEY" not in str(exc.value)
    assert "BACKUP_SECRET_KEY" not in str(exc.value)


def test_concurrent_requests_thread_safe():
    provider = GeminiProvider(
        api_key="PRIMARY_SECRET_KEY",
        backup_api_key="BACKUP_SECRET_KEY",
        model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        dimensions=3,
    )

    def fake_concurrent(url, *, params=None, json=None, timeout=60.0):
        prompt = json["contents"][0]["parts"][0]["text"]
        if "req-1" in prompt and params["key"] == "PRIMARY_SECRET_KEY":
            return _resp(429, url, {})
        return _resp(200, url, {"candidates": [{"content": {"parts": [{"text": f"ok:{prompt}"}]}}]})

    with patch("app.ai.providers.httpx.post", side_effect=fake_concurrent):
        with ThreadPoolExecutor(max_workers=4) as pool:
            results = list(
                pool.map(lambda i: provider.generate_text_with_meta("sys", f"req-{i}"), range(8))
            )

    assert results[1] == ("ok:req-1", "BACKUP")
    for i in (0, 2, 3, 4, 5, 6, 7):
        assert results[i] == (f"ok:req-{i}", "PRIMARY")


@pytest.mark.skipif(
    not (settings.GEMINI_API_KEY and settings.GEMINI_BACKUP_API_KEY),
    reason="Dual Gemini keys not configured",
)
def test_live_dual_key_verification():
    from scripts.verify_gemini_dual_key import main

    assert main() == 0
