import json
import logging
import math
import re
import time
from abc import ABC, abstractmethod
from typing import Any, Dict, List, Optional, Tuple

import httpx

from app.core.config import settings

logger = logging.getLogger(__name__)


class AIProviderError(RuntimeError):
    """Raised when no AI provider is configured or an upstream AI call fails."""


class LLMProvider(ABC):
    @abstractmethod
    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        """Generate a structured JSON response from the LLM."""


class EmbeddingProvider(ABC):
    @abstractmethod
    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        """Generate 1536-dimensional L2-normalized embeddings."""


def l2_normalize(vec: List[float]) -> List[float]:
    norm = math.sqrt(sum(x * x for x in vec))
    if norm == 0.0:
        return vec
    return [x / norm for x in vec]


class GeminiProvider(LLMProvider, EmbeddingProvider):
    def __init__(
        self,
        api_key: str,
        model: str,
        embedding_model: str,
        dimensions: int = 1536,
        backup_api_key: str = "",
    ):
        self.api_key = (api_key or "").strip()
        self.backup_api_key = (backup_api_key or "").strip()
        self.model = model
        self.embedding_model = embedding_model
        self.dimensions = dimensions
        self.base_url = "https://generativelanguage.googleapis.com/v1beta"

    def _redact(self, message: str) -> str:
        out = message
        for secret in (self.api_key, self.backup_api_key):
            if secret:
                out = out.replace(secret, "[REDACTED]")
        out = re.sub(r"([?&]key=)[^&\s'\"]+", r"\1[REDACTED]", out)
        return out

    def _post_with_fallback(
        self, url: str, payload: Dict[str, Any], op_name: str
    ) -> Tuple[httpx.Response, str]:
        keys: List[Tuple[str, str]] = []
        if self.api_key:
            keys.append(("PRIMARY", self.api_key))
        if self.backup_api_key and self.backup_api_key != self.api_key:
            keys.append(("BACKUP", self.backup_api_key))
        if not keys:
            raise AIProviderError(
                "No Gemini API key configured. Set GEMINI_API_KEY in backend/.env."
            )

        primary_label, primary_key = keys[0]
        has_backup = len(keys) > 1
        last_exc: Optional[Exception] = None

        try:
            resp = httpx.post(
                url,
                params={"key": primary_key},
                json=payload,
                timeout=60.0,
            )
            if resp.status_code == 429:
                if has_backup:
                    logger.warning("Gemini %s returned HTTP 429 for %s; falling back to BACKUP.", primary_label, op_name)
                else:
                    time.sleep(2.0)
                    resp = httpx.post(url, params={"key": primary_key}, json=payload, timeout=60.0)
                    resp.raise_for_status()
                    return resp, primary_label
            elif resp.status_code == 503:
                if has_backup:
                    logger.warning("Gemini %s returned HTTP 503 for %s; retrying/falling back to BACKUP.", primary_label, op_name)
                    time.sleep(1.0)
                else:
                    time.sleep(2.0)
                    resp = httpx.post(url, params={"key": primary_key}, json=payload, timeout=60.0)
                    resp.raise_for_status()
                    return resp, primary_label
            else:
                resp.raise_for_status()
                return resp, primary_label
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in (429, 503):
                raise AIProviderError(
                    f"Gemini {op_name} request failed: {self._redact(str(exc))}"
                ) from exc
            last_exc = exc
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if not has_backup:
                time.sleep(2.0)
                try:
                    resp = httpx.post(url, params={"key": primary_key}, json=payload, timeout=60.0)
                    resp.raise_for_status()
                    return resp, primary_label
                except httpx.HTTPError as retry_exc:
                    raise AIProviderError(
                        f"Gemini {op_name} request failed: {self._redact(str(retry_exc))}"
                    ) from retry_exc
            logger.warning("Gemini %s transport error for %s; falling back to BACKUP.", primary_label, op_name)

        if has_backup:
            backup_label, backup_key = keys[1]
            try:
                resp = httpx.post(
                    url,
                    params={"key": backup_key},
                    json=payload,
                    timeout=60.0,
                )
                resp.raise_for_status()
                return resp, backup_label
            except httpx.HTTPError as exc:
                raise AIProviderError(
                    f"Gemini {op_name} failed on both PRIMARY and BACKUP: {self._redact(str(exc))}"
                ) from exc

        raise AIProviderError(
            f"Gemini {op_name} request failed: {self._redact(str(last_exc))}"
        )

    def generate_text_with_meta(self, system_prompt: str, user_prompt: str) -> Tuple[str, str]:
        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {"temperature": 0.1},
        }
        resp, key_label = self._post_with_fallback(url, payload, "text generation")
        data = resp.json()
        try:
            text_out = data["candidates"][0]["content"]["parts"][0]["text"]
            return str(text_out), key_label
        except (KeyError, IndexError, TypeError) as exc:
            raise AIProviderError(f"Invalid text response from Gemini: {exc}") from exc

    def generate_text(self, system_prompt: str, user_prompt: str) -> str:
        text_out, _ = self.generate_text_with_meta(system_prompt, user_prompt)
        return text_out

    def generate_json_with_meta(self, system_prompt: str, user_prompt: str) -> Tuple[Dict[str, Any], str]:
        url = f"{self.base_url}/models/{self.model}:generateContent"
        payload = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": {
                "temperature": 0.1,
                "responseMimeType": "application/json",
            },
        }
        resp, key_label = self._post_with_fallback(url, payload, "generation")
        data = resp.json()
        try:
            text_out = data["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text_out), key_label
        except (KeyError, IndexError, json.JSONDecodeError) as exc:
            raise AIProviderError(f"Invalid JSON response from Gemini: {exc}") from exc

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        parsed, _ = self.generate_json_with_meta(system_prompt, user_prompt)
        return parsed

    def embed_texts_with_meta(self, texts: List[str]) -> Tuple[List[List[float]], str]:
        if not texts:
            return [], "NONE"
        url = f"{self.base_url}/models/{self.embedding_model}:batchEmbedContents"
        requests_payload = [
            {
                "model": f"models/{self.embedding_model}",
                "content": {"parts": [{"text": t}]},
                "outputDimensionality": self.dimensions,
            }
            for t in texts
        ]
        resp, key_label = self._post_with_fallback(
            url, {"requests": requests_payload}, "embedding"
        )
        embeddings: List[List[float]] = []
        for item in resp.json().get("embeddings", []):
            vec = [float(x) for x in item.get("values", [])]
            if len(vec) != self.dimensions:
                raise AIProviderError(
                    f"Embedding dimension mismatch: expected {self.dimensions}, got {len(vec)}"
                )
            embeddings.append(l2_normalize(vec))
        return embeddings, key_label

    def embed_texts(self, texts: List[str]) -> List[List[float]]:
        embeddings, _ = self.embed_texts_with_meta(texts)
        return embeddings


class OllamaProvider(LLMProvider):
    def __init__(self, base_url: str, model: str):
        self.base_url = base_url.rstrip("/")
        self.model = model

    def generate_json(self, system_prompt: str, user_prompt: str) -> Dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.1},
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        try:
            resp = httpx.post(url, json=payload, timeout=120.0)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            raise AIProviderError(f"Ollama request failed: {exc}") from exc

        try:
            content = resp.json()["message"]["content"]
            return json.loads(content)
        except (KeyError, json.JSONDecodeError) as exc:
            raise AIProviderError(f"Invalid JSON response from Ollama: {exc}") from exc


def get_llm_provider() -> LLMProvider:
    if settings.GEMINI_API_KEY or settings.GEMINI_BACKUP_API_KEY:
        return GeminiProvider(
            api_key=settings.GEMINI_API_KEY,
            model=settings.GEMINI_MODEL,
            embedding_model=settings.GEMINI_EMBEDDING_MODEL,
            dimensions=settings.EMBEDDING_DIMENSIONS,
            backup_api_key=settings.GEMINI_BACKUP_API_KEY,
        )
    if settings.OLLAMA_BASE_URL:
        return OllamaProvider(
            base_url=settings.OLLAMA_BASE_URL,
            model=settings.OLLAMA_MODEL,
        )
    raise AIProviderError(
        "No LLM provider configured. Set GEMINI_API_KEY or OLLAMA_BASE_URL in backend/.env."
    )


def get_embedding_provider() -> Optional[EmbeddingProvider]:
    if settings.GEMINI_API_KEY or settings.GEMINI_BACKUP_API_KEY:
        return GeminiProvider(
            api_key=settings.GEMINI_API_KEY,
            model=settings.GEMINI_MODEL,
            embedding_model=settings.GEMINI_EMBEDDING_MODEL,
            dimensions=settings.EMBEDDING_DIMENSIONS,
            backup_api_key=settings.GEMINI_BACKUP_API_KEY,
        )
    return None
