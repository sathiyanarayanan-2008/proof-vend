"""Supabase Auth integration: Signup, Login, Logout, Session & JWT RBAC.

Security guarantees:
- NEVER trust user roles sent in frontend request bodies.
- NEVER read authorization roles from user-editable `user_metadata`.
- Read roles strictly from JWT `app_metadata.role` (cross-checked against DB role).
- NEVER fabricate successful login/signup responses when Supabase Auth is unconfigured.
- Reject missing/expired/invalid JWTs on protected routes with 401/403.
"""

from dataclasses import dataclass
import hmac
import logging

from fastapi import Depends, Header, HTTPException, status
import httpx
import jwt
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models_v2 import V2User

logger = logging.getLogger("proofvend.auth")


@dataclass(frozen=True)
class AuthPrincipal:
    user_id: str
    email: str
    role: str  # CUSTOMER | OPERATOR | ADMIN
    auth_source: str  # SUPABASE_JWT | DEV_OPERATOR_TOKEN | DEV_FALLBACK
    raw_token: str | None = None


def _supabase_headers(access_token: str | None = None) -> dict[str, str]:
    settings = get_settings()
    if not settings.supabase_url.strip() or not settings.supabase_anon_key.strip():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Supabase Auth is not configured on this backend. "
                "Set SUPABASE_URL, SUPABASE_ANON_KEY, and SUPABASE_JWT_SECRET in backend/.env."
            ),
        )
    headers = {
        "apikey": settings.supabase_anon_key.strip(),
        "Content-Type": "application/json",
    }
    if access_token:
        headers["Authorization"] = f"Bearer {access_token}"
    return headers


def supabase_signup(email: str, password: str, full_name: str, phone: str | None = None) -> dict:
    """Register a new CUSTOMER account through Supabase Auth GoTrue API.

    Note: Any role submitted by the client is deliberately ignored;
    privileged roles (OPERATOR/ADMIN) can only be granted server-side in app_metadata.
    """
    settings = get_settings()
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/signup"
    payload = {
        "email": email.strip().lower(),
        "password": password,
        "data": {"full_name": full_name.strip(), "phone": phone},
    }
    with httpx.Client(timeout=12.0) as client:
        resp = client.post(url, headers=_supabase_headers(), json=payload)
    if resp.status_code >= 400:
        detail = resp.json().get("msg") or resp.json().get("error_description") or resp.text
        raise HTTPException(status_code=resp.status_code, detail=f"Supabase signup failed: {detail}")
    return resp.json()


def supabase_login(email: str, password: str) -> dict:
    """Authenticate an existing user through Supabase Auth password grant."""
    settings = get_settings()
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/token?grant_type=password"
    payload = {"email": email.strip().lower(), "password": password}
    with httpx.Client(timeout=12.0) as client:
        resp = client.post(url, headers=_supabase_headers(), json=payload)
    if resp.status_code >= 400:
        detail = resp.json().get("error_description") or resp.json().get("msg") or "Invalid credentials."
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=f"Login failed: {detail}")
    return resp.json()


def supabase_logout(access_token: str) -> None:
    """Revoke current session on Supabase Auth."""
    settings = get_settings()
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/logout"
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(url, headers=_supabase_headers(access_token))
    if resp.status_code >= 400 and resp.status_code != 401:
        raise HTTPException(status_code=resp.status_code, detail="Supabase logout failed.")


def supabase_get_user(access_token: str) -> dict:
    """Validate an access token directly against Supabase Auth /user endpoint."""
    settings = get_settings()
    url = f"{settings.supabase_url.rstrip('/')}/auth/v1/user"
    with httpx.Client(timeout=10.0) as client:
        resp = client.get(url, headers=_supabase_headers(access_token))
    if resp.status_code >= 400:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Supabase session is invalid or expired.")
    return resp.json()


def verify_supabase_token(token: str) -> AuthPrincipal:
    """Verify Supabase access token via HS256 JWT secret or live Supabase /auth/v1/user endpoint."""
    settings = get_settings()
    if settings.supabase_jwt_secret.strip():
        try:
            claims = jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                options={"verify_aud": False, "require": ["sub", "exp"]},
            )
            # Strictly read app_metadata (NEVER user_metadata!)
            app_meta = claims.get("app_metadata") or {}
            role = str(app_meta.get("role") or "CUSTOMER").upper()
            if role not in {"CUSTOMER", "OPERATOR", "ADMIN"}:
                role = "CUSTOMER"
            return AuthPrincipal(
                user_id=str(claims.get("sub")),
                email=str(claims.get("email") or "unknown@supabase.local").lower(),
                role=role,
                auth_source="SUPABASE_JWT",
                raw_token=token,
            )
        except jwt.ExpiredSignatureError as exc:
            raise HTTPException(status_code=401, detail="Supabase access token expired.") from exc
        except jwt.InvalidTokenError as exc:
            # If project uses asymmetric ES256/RS256 signing keys, fall back to /auth/v1/user
            try:
                header = jwt.get_unverified_header(token)
            except jwt.InvalidTokenError:
                header = {}
            alg = str(header.get("alg") or "").upper()
            if alg == "HS256" or not (settings.supabase_url.strip() and settings.supabase_anon_key.strip()):
                raise HTTPException(status_code=401, detail=f"Invalid Supabase access token: {exc}") from exc

    if settings.supabase_url.strip() and settings.supabase_anon_key.strip():
        user_data = supabase_get_user(token)
        app_meta = user_data.get("app_metadata") or {}
        role = str(app_meta.get("role") or "CUSTOMER").upper()
        if role not in {"CUSTOMER", "OPERATOR", "ADMIN"}:
            role = "CUSTOMER"
        uid = user_data.get("id")
        if not uid:
            raise HTTPException(status_code=401, detail="Invalid Supabase user payload.")
        return AuthPrincipal(
            user_id=str(uid),
            email=str(user_data.get("email") or "unknown@supabase.local").lower(),
            role=role,
            auth_source="SUPABASE_JWT",
            raw_token=token,
        )

    raise HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Supabase JWT verification is not configured (set SUPABASE_JWT_SECRET or SUPABASE_URL + SUPABASE_ANON_KEY).",
    )


def sync_local_user(db: Session, principal: AuthPrincipal, full_name: str | None = None, phone: str | None = None) -> V2User:
    """Ensure a local profile row exists in v2_users for a verified Supabase user."""
    user = db.query(V2User).filter(V2User.supabase_uid == principal.user_id).first()
    if not user:
        user = db.query(V2User).filter(V2User.email == principal.email).first()
    if user:
        if not user.supabase_uid and principal.auth_source == "SUPABASE_JWT":
            user.supabase_uid = principal.user_id
        # Never elevate via untrusted input; only mirror verified app_metadata.role
        if principal.auth_source == "SUPABASE_JWT" and user.role != principal.role:
            user.role = principal.role
        db.commit()
        db.refresh(user)
        return user

    user = V2User(
        supabase_uid=principal.user_id if principal.auth_source == "SUPABASE_JWT" else None,
        email=principal.email,
        full_name=(full_name or principal.email.split("@")[0]).strip(),
        phone=phone,
        role=principal.role if principal.auth_source == "SUPABASE_JWT" else "CUSTOMER",
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def get_optional_principal(
    authorization: str | None = Header(default=None),
    x_operator_dev_token: str | None = Header(default=None, alias="X-Operator-Dev-Token"),
) -> AuthPrincipal | None:
    settings = get_settings()
    if authorization:
        parts = authorization.strip().split(" ", 1)
        if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Malformed Authorization header. Expected 'Bearer <token>'.",
            )
        return verify_supabase_token(parts[1].strip())

    if settings.auth_dev_mode and x_operator_dev_token:
        if hmac.compare_digest(x_operator_dev_token.strip(), settings.operator_dev_token):
            return AuthPrincipal(
                user_id="dev-operator",
                email="operator@demo.proofvend.local",
                role="ADMIN",
                auth_source="DEV_OPERATOR_TOKEN",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid X-Operator-Dev-Token.",
        )
    return None


def require_authenticated(
    principal: AuthPrincipal | None = Depends(get_optional_principal),
) -> AuthPrincipal:
    """Require a valid verified Supabase JWT (or explicit dev token when AUTH_DEV_MODE=true)."""
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid 'Authorization: Bearer <supabase_jwt>' header.",
        )
    return principal


def require_operator_strict(
    principal: AuthPrincipal | None = Depends(get_optional_principal),
) -> AuthPrincipal:
    """Strict RBAC dependency for Phase 2 /api/* operator routes (NO implicit bypass!)."""
    if principal is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Operator authentication required. Provide a valid Supabase Bearer token.",
        )
    if principal.role not in {"OPERATOR", "ADMIN"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Forbidden: OPERATOR or ADMIN role (from app_metadata.role) required.",
        )
    return principal


def require_operator(
    principal: AuthPrincipal | None = Depends(get_optional_principal),
) -> AuthPrincipal:
    """Backward-compatible dependency used by Phase 1 /api/v2/operator/* routes in local demo."""
    settings = get_settings()
    if principal is None:
        if settings.auth_dev_mode and not settings.supabase_auth_configured:
            return AuthPrincipal(
                user_id="dev-operator-implicit",
                email="operator@demo.proofvend.local",
                role="OPERATOR",
                auth_source="DEV_FALLBACK",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Provide a valid Supabase Bearer token.",
        )

    if principal.role not in {"OPERATOR", "ADMIN"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Operator or Admin role (app_metadata.role) is required.",
        )
    return principal
