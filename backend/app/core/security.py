import json
import time
from typing import Any, Dict, Optional
from uuid import UUID

import httpx
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient
from pydantic import BaseModel

from app.core.config import settings

_bearer_scheme = HTTPBearer(auto_error=False)
_jwks_client: Optional[PyJWKClient] = None
_jwks_client_ts: float = 0.0
_JWKS_TTL_SECONDS = 3600


class AuthenticatedUser(BaseModel):
    id: UUID
    email: str
    full_name: Optional[str] = None
    claims: Dict[str, Any] = {}


def _get_jwks_client() -> Optional[PyJWKClient]:
    global _jwks_client, _jwks_client_ts
    if not settings.SUPABASE_URL:
        return None
    now = time.time()
    if _jwks_client is None or (now - _jwks_client_ts) > _JWKS_TTL_SECONDS:
        jwks_url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/.well-known/jwks.json"
        _jwks_client = PyJWKClient(jwks_url)
        _jwks_client_ts = now
    return _jwks_client


def _verify_via_supabase_auth(token: str) -> Dict[str, Any]:
    """Validate token via Supabase Auth /user endpoint (handles HS256, revoked sessions, and user metadata)."""
    if not settings.SUPABASE_URL or not settings.SUPABASE_ANON_KEY:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Supabase authentication is not configured on the server.",
        )
    url = f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1/user"
    headers = {
        "apikey": settings.SUPABASE_ANON_KEY,
        "Authorization": f"Bearer {token}",
    }
    try:
        resp = httpx.get(url, headers=headers, timeout=10.0)
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Unable to reach authentication service.",
        ) from exc

    if resp.status_code != 200:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token.",
        )
    data = resp.json()
    return {
        "sub": data.get("id"),
        "email": data.get("email"),
        "user_metadata": data.get("user_metadata") or {},
        "role": data.get("role") or "authenticated",
    }


def decode_and_verify_jwt(token: str) -> AuthenticatedUser:
    """Verify Supabase JWT and require both sub and email claims."""
    payload: Optional[Dict[str, Any]] = None

    try:
        unverified_header = jwt.get_unverified_header(token)
        alg = unverified_header.get("alg", "")
        if alg in ("RS256", "ES256") and (client := _get_jwks_client()) is not None:
            signing_key = client.get_signing_key_from_jwt(token)
            payload = jwt.decode(
                token,
                signing_key.key,
                algorithms=[alg],
                options={"verify_aud": False},
            )
    except Exception:
        payload = None

    if payload is None:
        payload = _verify_via_supabase_auth(token)

    sub = payload.get("sub")
    email = payload.get("email")
    if not sub or not email:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token must include both sub and email claims.",
        )

    try:
        user_id = UUID(str(sub))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid subject claim in authentication token.",
        ) from exc

    user_meta = payload.get("user_metadata") or {}
    full_name = user_meta.get("full_name") if isinstance(user_meta, dict) else None

    return AuthenticatedUser(
        id=user_id,
        email=str(email),
        full_name=full_name,
        claims={
            "sub": str(user_id),
            "email": str(email),
            "role": payload.get("role", "authenticated"),
        },
    )


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
) -> AuthenticatedUser:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token.",
        )
    return decode_and_verify_jwt(credentials.credentials)


def serialize_jwt_claims(user: AuthenticatedUser) -> str:
    return json.dumps({"sub": str(user.id), "email": user.email, "role": "authenticated"})
