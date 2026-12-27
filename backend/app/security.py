"""Device authentication and security helpers."""

import hashlib
import hmac
from fastapi import Header, HTTPException, status

from .config import get_settings


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def verify_api_key(raw_key: str, stored_hash: str) -> bool:
    if not raw_key or not stored_hash:
        return False
    candidate = hash_api_key(raw_key)
    return hmac.compare_digest(candidate, stored_hash)


def extract_device_key(
    x_device_api_key: str | None = Header(default=None, alias="X-Device-API-Key"),
) -> str:
    if not x_device_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-Device-API-Key header. Telemetry must come from an authenticated device.",
        )
    return x_device_api_key.strip()


def require_admin_key_optional(
    x_admin_api_key: str | None = Header(default=None, alias="X-Admin-API-Key"),
) -> bool:
    settings = get_settings()
    if settings.environment.lower() == "development":
        return True
    if not x_admin_api_key or not hmac.compare_digest(x_admin_api_key.strip(), settings.admin_api_key):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Valid X-Admin-API-Key required for this administrative action.",
        )
    return True
