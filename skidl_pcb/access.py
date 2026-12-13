"""Caller checks for the published editor."""

from __future__ import annotations

import os
import time
from collections import defaultdict, deque

import jwt
from fastapi import HTTPException, Request
from jwt import PyJWKClient

LOOPBACK = {"127.0.0.1", "::1", "localhost", "testclient"}
WRITE_LIMIT = 30
WRITE_WINDOW = 60
_writes: dict[str, deque[float]] = defaultdict(deque)
_jwks: PyJWKClient | None = None


def published() -> bool:
    return bool(os.environ.get("CURSOR_APP_ID") or os.environ.get("VERCEL"))


def _client_host(request: Request) -> str:
    if request.client and request.client.host:
        return request.client.host
    return ""


def _jwks_client() -> PyJWKClient:
    global _jwks
    if _jwks is None:
        issuer = os.environ.get("CURSOR_APP_IDENTITY_ISSUER", "").rstrip("/")
        if not issuer:
            raise HTTPException(401, "Sign in required.")
        _jwks = PyJWKClient(issuer + "/keys", cache_keys=True)
    return _jwks


def _verify_token(token: str) -> dict:
    app_id = os.environ.get("CURSOR_APP_ID", "")
    issuer = os.environ.get("CURSOR_APP_IDENTITY_ISSUER", "").rstrip("/")
    if not app_id or not issuer or not token:
        raise HTTPException(401, "Sign in required.")
    try:
        signing_key = _jwks_client().get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=app_id,
            issuer=issuer,
            leeway=60,
        )
    except Exception as exc:
        raise HTTPException(401, "Sign in required.") from exc
    subject = str(claims.get("sub") or "")
    if not subject:
        raise HTTPException(401, "Sign in required.")
    return {"sub": subject, "kind": str(claims.get("kind") or "person")}


def require_viewer(request: Request) -> dict:
    token = request.headers.get("x-cursor-identity-v2") or request.headers.get("x-cursor-identity") or ""
    if published():
        return _verify_token(token)
    if _client_host(request) in LOOPBACK:
        return {"sub": "local", "kind": "person"}
    raise HTTPException(401, "Sign in required.")


def limit_writes(viewer: dict) -> None:
    now = time.monotonic()
    bucket = _writes[viewer["sub"]]
    while bucket and now - bucket[0] > WRITE_WINDOW:
        bucket.popleft()
    if len(bucket) >= WRITE_LIMIT:
        raise HTTPException(429, "Too many changes. Try again in a minute.")
    bucket.append(now)
