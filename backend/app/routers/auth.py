"""Authentication API routes backed strictly by Supabase Auth."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models_v2 import AuditLog
from ..schemas_v2 import AuthLoginIn, AuthRegisterIn, UserProfileOut, UserProfileUpdateIn
from ..services.supabase_auth import (
    AuthPrincipal,
    require_authenticated,
    supabase_get_user,
    supabase_login,
    supabase_logout,
    supabase_signup,
    sync_local_user,
    verify_supabase_token,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(payload: AuthRegisterIn, db: Session = Depends(get_db)):
    """Register a new CUSTOMER account through Supabase Auth.

    Security: Roles cannot be supplied by the client. All public signups start as CUSTOMER.
    Returns 503 if SUPABASE_URL / SUPABASE_ANON_KEY are not configured.
    """
    result = supabase_signup(
        email=payload.email,
        password=payload.password,
        full_name=payload.full_name,
        phone=payload.phone,
    )
    user_obj = result.get("user") or result
    supabase_uid = user_obj.get("id")
    if supabase_uid:
        principal = AuthPrincipal(
            user_id=str(supabase_uid),
            email=payload.email.lower(),
            role="CUSTOMER",
            auth_source="SUPABASE_JWT",
        )
        local = sync_local_user(db, principal, full_name=payload.full_name, phone=payload.phone)
        db.add(
            AuditLog(
                actor=local.email,
                actor_role="CUSTOMER",
                action="USER_REGISTERED",
                entity_type="USER",
                entity_id=str(local.id),
                details={"provider": "supabase_auth"},
            )
        )
        db.commit()
    return {
        "message": "Registration submitted via Supabase Auth.",
        "email": payload.email.lower(),
        "role": "CUSTOMER",
        "session": result.get("session"),
        "email_confirmation_required": result.get("session") is None,
    }


@router.post("/login")
def login(payload: AuthLoginIn, db: Session = Depends(get_db)):
    """Authenticate user via Supabase Auth and return verified session tokens."""
    token_data = supabase_login(email=payload.email, password=payload.password)
    access_token = token_data.get("access_token")
    if not access_token:
        raise HTTPException(status_code=401, detail="Supabase Auth did not return an access token.")

    settings = get_settings()
    if settings.supabase_auth_configured:
        principal = verify_supabase_token(access_token)
    else:
        sb_user = supabase_get_user(access_token)
        app_meta = sb_user.get("app_metadata") or {}
        role = str(app_meta.get("role") or "CUSTOMER").upper()
        if role not in {"CUSTOMER", "OPERATOR", "ADMIN"}:
            role = "CUSTOMER"
        principal = AuthPrincipal(
            user_id=str(sb_user.get("id")),
            email=str(sb_user.get("email") or payload.email).lower(),
            role=role,
            auth_source="SUPABASE_JWT",
            raw_token=access_token,
        )

    local = sync_local_user(db, principal)
    return {
        "access_token": access_token,
        "refresh_token": token_data.get("refresh_token"),
        "token_type": token_data.get("token_type", "bearer"),
        "expires_in": token_data.get("expires_in"),
        "user": {
            "id": str(local.id),
            "supabase_uid": local.supabase_uid,
            "email": local.email,
            "full_name": local.full_name,
            "role": local.role,
        },
    }


@router.post("/logout")
def logout(principal: AuthPrincipal = Depends(require_authenticated)):
    """Revoke active Supabase Auth session."""
    if principal.raw_token and principal.auth_source == "SUPABASE_JWT":
        supabase_logout(principal.raw_token)
    return {"message": "Logged out successfully.", "user": principal.email}


@router.get("/session")
def verify_session(principal: AuthPrincipal = Depends(require_authenticated)):
    """Verify current JWT session without trusting client-side claims."""
    return {
        "authenticated": True,
        "user_id": principal.user_id,
        "email": principal.email,
        "role": principal.role,
        "auth_source": principal.auth_source,
    }


@router.get("/me", response_model=UserProfileOut)
def get_me(
    principal: AuthPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
):
    local = sync_local_user(db, principal)
    return UserProfileOut(
        id=local.id,
        supabase_uid=local.supabase_uid,
        email=local.email,
        full_name=local.full_name,
        phone=local.phone,
        role=local.role,
        is_active=local.is_active,
        auth_source=principal.auth_source,
        created_at=local.created_at,
    )


@router.patch("/me", response_model=UserProfileOut)
def update_me(
    payload: UserProfileUpdateIn,
    principal: AuthPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
):
    """Update authenticated customer profile (full_name and phone only; role is immutable)."""
    local = sync_local_user(db, principal)
    if payload.full_name is not None:
        local.full_name = payload.full_name.strip()
    if payload.phone is not None:
        local.phone = payload.phone.strip() or None
    db.add(
        AuditLog(
            actor=local.email,
            actor_role=local.role,
            action="PROFILE_UPDATED",
            entity_type="USER",
            entity_id=str(local.id),
            details={"fields": list(payload.model_dump(exclude_unset=True).keys())},
        )
    )
    db.commit()
    db.refresh(local)
    return UserProfileOut(
        id=local.id,
        supabase_uid=local.supabase_uid,
        email=local.email,
        full_name=local.full_name,
        phone=local.phone,
        role=local.role,
        is_active=local.is_active,
        auth_source=principal.auth_source,
        created_at=local.created_at,
    )
