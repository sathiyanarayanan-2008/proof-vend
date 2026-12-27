"""Canonical Phase 2 Transaction API routes (/api/transactions)."""

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from ..billing import BillingError, calculate_estimated_amount, round_litres
from ..database import get_db
from ..models_v2 import AuditLog, V2Transaction
from ..routers.machines import find_machine
from ..schemas_v2 import TransactionCreateIn, TransactionOut, TransactionPatchIn
from ..services.supabase_auth import AuthPrincipal, get_optional_principal, require_authenticated, sync_local_user

router = APIRouter(prefix="/api/transactions", tags=["Transactions"])

# Strict state machine transitions — prevents invalid jumps or client manipulation
ALLOWED_TRANSITIONS: dict[str, set[str]] = {
    "CREATED": {"PAYMENT_PENDING", "CANCELLED", "FAILED"},
    "PAYMENT_PENDING": {"CANCELLED", "FAILED"},
    "PAID": {"DISPENSING", "CANCELLED"},
    "DISPENSING": {"FAULT_STOPPED", "CANCELLED"},
    "COMPLETED": set(),
    "FAILED": set(),
    "CANCELLED": set(),
    "FAULT_STOPPED": set(),
}


def _find_tx(db: Session, identifier: str) -> V2Transaction | None:
    try:
        uid = uuid.UUID(identifier)
        found = db.get(V2Transaction, uid)
        if found:
            return found
    except ValueError:
        pass
    return db.query(V2Transaction).filter(V2Transaction.reference_code == identifier.strip().upper()).first()


@router.post("", response_model=TransactionOut, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreateIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal | None = Depends(get_optional_principal),
):
    machine = find_machine(db, payload.machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail=f"Machine '{payload.machine_id}' not found.")
    if not machine.is_enabled or machine.status in {"DISABLED", "FAULT_LOCKED", "MAINTENANCE", "OFFLINE", "DISPENSING"}:
        raise HTTPException(
            status_code=409,
            detail=f"Machine '{machine.machine_code}' is currently unavailable ({machine.status}).",
        )
    if payload.requested_litres > machine.tank_capacity_litres:
        raise HTTPException(
            status_code=400,
            detail=(
                f"Requested quantity ({payload.requested_litres} L) exceeds machine capacity "
                f"({machine.tank_capacity_litres} L)."
            ),
        )

    try:
        estimated = calculate_estimated_amount(payload.requested_litres, machine.price_per_litre)
    except BillingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    user_id = None
    if principal:
        local = sync_local_user(db, principal)
        user_id = local.id

    tx = V2Transaction(
        reference_code=f"PV2-{uuid.uuid4().hex[:8].upper()}",
        user_id=user_id,
        machine_id=machine.id,
        device_id=machine.device.id if machine.device else None,
        status="CREATED",
        mode=machine.operating_mode,
        is_simulated=machine.operating_mode == "SIMULATION",
        requested_litres=round_litres(payload.requested_litres),
        price_per_litre=machine.price_per_litre,
        estimated_amount=estimated,
    )
    db.add(tx)
    db.flush()
    db.add(
        AuditLog(
            actor=principal.email if principal else "guest",
            actor_role=principal.role if principal else "CUSTOMER",
            action="TRANSACTION_CREATED",
            entity_type="TRANSACTION",
            entity_id=str(tx.id),
            details={"machine_code": machine.machine_code, "requested_litres": str(tx.requested_litres)},
        )
    )
    db.commit()
    db.refresh(tx)
    return tx


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    status_filter: str | None = Query(default=None, alias="status"),
    mode: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    q = db.query(V2Transaction)
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        q = q.filter(V2Transaction.user_id == local.id)
    if status_filter:
        q = q.filter(V2Transaction.status == status_filter.upper())
    if mode:
        q = q.filter(V2Transaction.mode == mode.upper())
    return q.order_by(V2Transaction.created_at.desc()).limit(limit).all()


@router.get("/{transaction_id}", response_model=TransactionOut)
def get_transaction(
    transaction_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    tx = _find_tx(db, transaction_id)
    if not tx:
        raise HTTPException(status_code=404, detail=f"Transaction '{transaction_id}' not found.")
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you can only view your own transactions.")
    return tx


@router.patch("/{transaction_id}", response_model=TransactionOut)
def patch_transaction(
    transaction_id: str,
    payload: TransactionPatchIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    """Update transaction status strictly along allowed lifecycle transitions.

    Financial/sensor fields (delivered_litres, actual_charge, refund_due) are
    NOT editable through this endpoint under any role.
    """
    tx = _find_tx(db, transaction_id)
    if not tx:
        raise HTTPException(status_code=404, detail=f"Transaction '{transaction_id}' not found.")
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you can only modify your own transactions.")

    if payload.status and payload.status != tx.status:
        allowed = ALLOWED_TRANSITIONS.get(tx.status, set())
        if payload.status not in allowed:
            raise HTTPException(
                status_code=409,
                detail=f"Invalid transaction state transition: {tx.status} -> {payload.status}. Allowed: {sorted(allowed)}",
            )
        # Only operators may mark DISPENSING -> FAULT_STOPPED directly
        if payload.status == "FAULT_STOPPED" and principal.role not in {"OPERATOR", "ADMIN"}:
            raise HTTPException(status_code=403, detail="Only OPERATOR/ADMIN can set FAULT_STOPPED.")
        tx.status = payload.status
        if payload.status == "DISPENSING":
            tx.started_at = datetime.now(timezone.utc)

    if payload.completion_reason is not None:
        tx.completion_reason = payload.completion_reason.strip()

    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="TRANSACTION_PATCHED",
            entity_type="TRANSACTION",
            entity_id=str(tx.id),
            details={"new_status": tx.status},
        )
    )
    db.commit()
    db.refresh(tx)
    return tx
