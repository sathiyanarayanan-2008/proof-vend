"""Phase 5 Digital Payment Engine, Webhooks, Billing Finalization & Refund Engine APIs.

Security & Honesty Guarantees:
- Never exposes RAZORPAY_KEY_SECRET or RAZORPAY_WEBHOOK_SECRET to frontend.
- Verifies Razorpay HMAC-SHA256 payment signatures & webhook signatures server-side.
- Persists webhook `event_id` in `webhook_events` to block duplicate/replay attacks.
- Final billing strictly reads authenticated SensorTelemetry rows (never client quantities).
- Never marks a refund PROCESSED unless confirmed by the payment provider API or webhook.
"""

from datetime import datetime, timezone
from decimal import Decimal
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ..billing import ZERO_MONEY, round_money
from ..config import get_settings
from ..database import get_db
from ..models_v2 import AuditLog, FaultEvent, V2Payment, V2Refund, V2Transaction
from ..models_webhook import WebhookEvent
from ..services.billing_workflow import finalize_delivery_from_telemetry
from ..services.razorpay_service import (
    create_razorpay_order,
    issue_razorpay_refund,
    verify_payment_signature,
    verify_webhook_signature,
)
from ..services.supabase_auth import AuthPrincipal, require_authenticated, require_operator, sync_local_user
from ..websocket import ws_manager

router = APIRouter(prefix="/api", tags=["Phase 5 Payments & Refunds"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _payment_dict(p: V2Payment, tx: V2Transaction | None = None) -> dict:
    return {
        "id": str(p.id),
        "transaction_id": str(p.transaction_id),
        "reference_code": tx.reference_code if tx else None,
        "provider": p.provider,
        "gateway_order_id": p.gateway_order_id,
        "gateway_payment_id": p.gateway_payment_id,
        "amount": str(p.amount),
        "currency": p.currency,
        "status": p.status,
        "signature_verified": p.signature_verified,
        "webhook_verified": p.webhook_verified,
        "failure_reason": p.failure_reason,
        "is_demo": p.is_demo,
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


def _refund_dict(r: V2Refund) -> dict:
    return {
        "id": str(r.id),
        "transaction_id": str(r.transaction_id),
        "payment_id": str(r.payment_id) if r.payment_id else None,
        "idempotency_key": r.idempotency_key,
        "refund_type": r.refund_type,
        "amount_due": str(r.amount_due),
        "amount_processed": str(r.amount_processed),
        "status": r.status,
        "gateway_refund_id": r.gateway_refund_id,
        "reason": r.reason,
        "failure_reason": r.failure_reason,
        "retry_count": r.retry_count,
        "last_attempted_at": r.last_attempted_at.isoformat() if r.last_attempted_at else None,
        "is_demo": r.is_demo,
        "created_at": r.created_at.isoformat(),
        "processed_at": r.processed_at.isoformat() if r.processed_at else None,
    }


def _check_tx_ownership(db: Session, tx: V2Transaction, principal: AuthPrincipal) -> None:
    if principal.role in {"OPERATOR", "ADMIN"}:
        return
    local = sync_local_user(db, principal)
    if tx.user_id != local.id:
        raise HTTPException(status_code=403, detail="Forbidden: you do not own this transaction.")


# ---------------------------------------------------------------------------
# MODULE 1: PAYMENT INITIATION (RAZORPAY TEST MODE)
# ---------------------------------------------------------------------------
class CreatePaymentOrderIn(BaseModel):
    transaction_id: str = Field(min_length=4, max_length=80)
    currency: str = Field(default="INR", pattern="^INR$")


@router.post("/payments/orders", status_code=status.HTTP_201_CREATED)
def create_payment_order_p5(
    payload: CreatePaymentOrderIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    """Create a server-side Razorpay Test Mode order linked to an existing transaction."""
    tx = None
    try:
        tx = db.query(V2Transaction).options(joinedload(V2Transaction.payment)).filter(V2Transaction.id == uuid.UUID(payload.transaction_id)).first()
    except ValueError:
        tx = db.query(V2Transaction).options(joinedload(V2Transaction.payment)).filter(V2Transaction.reference_code == payload.transaction_id.upper()).first()

    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    _check_tx_ownership(db, tx, principal)

    if tx.status in {"PAID", "DISPENSING", "COMPLETED"}:
        raise HTTPException(status_code=409, detail=f"Transaction already in '{tx.status}' status.")
    if tx.estimated_amount <= ZERO_MONEY:
        raise HTTPException(status_code=400, detail="Transaction amount must be positive.")

    # Idempotent return if an active ORDER_CREATED payment already exists
    if tx.payment and tx.payment.status == "ORDER_CREATED":
        settings = get_settings()
        return {
            "idempotent": True,
            "payment": _payment_dict(tx.payment, tx),
            "checkout": {
                "key_id": settings.razorpay_key_id if settings.razorpay_configured and not tx.payment.is_demo else None,
                "order_id": tx.payment.gateway_order_id,
                "amount_paise": int((tx.payment.amount * Decimal("100")).to_integral_value()),
                "currency": "INR",
                "name": "ProofVend 2.0",
                "description": f"Water order {tx.reference_code} ({tx.requested_litres} L)",
            },
        }

    order = create_razorpay_order(
        amount_inr=tx.estimated_amount,
        receipt=tx.reference_code,
        notes={"transaction_id": str(tx.id), "reference_code": tx.reference_code},
    )
    payment = V2Payment(
        transaction_id=tx.id,
        provider=order.provider,
        gateway_order_id=order.order_id,
        amount=order.amount,
        currency=order.currency,
        status="ORDER_CREATED",
        idempotency_key=f"idem-ord-{tx.id}",
        is_demo=order.is_demo,
        raw_metadata={"note": order.note},
    )
    tx.status = "PAYMENT_PENDING"
    db.add(payment)
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="PAYMENT_ORDER_CREATED",
            entity_type="PAYMENT",
            entity_id=order.order_id,
            details={"transaction_id": str(tx.id), "amount": str(order.amount), "provider": order.provider},
        )
    )
    db.commit()
    db.refresh(payment)

    return {
        "idempotent": False,
        "payment": _payment_dict(payment, tx),
        "checkout": {
            "key_id": order.key_id_public,
            "order_id": order.order_id,
            "amount_paise": order.amount_paise,
            "currency": order.currency,
            "name": "ProofVend 2.0",
            "description": f"Water order {tx.reference_code} ({tx.requested_litres} L)",
            "note": order.note,
        },
    }


@router.post("/payments/orders/{order_id}/cancel")
def cancel_payment_order(
    order_id: str,
    reason: str = Query(default="Cancelled by customer"),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    pay = db.query(V2Payment).filter(V2Payment.gateway_order_id == order_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment order not found.")
    tx = db.get(V2Transaction, pay.transaction_id)
    if tx:
        _check_tx_ownership(db, tx, principal)
    if pay.status == "CAPTURED":
        raise HTTPException(status_code=409, detail="Cannot cancel a captured payment.")

    pay.status = "FAILED"
    pay.failure_reason = reason[:240]
    if tx and tx.status == "PAYMENT_PENDING":
        tx.status = "CANCELLED"
        tx.completion_reason = f"Payment cancelled: {reason[:200]}"
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="PAYMENT_CANCELLED",
            entity_type="PAYMENT",
            entity_id=order_id,
            details={"reason": reason},
        )
    )
    db.commit()
    return _payment_dict(pay, tx)


# ---------------------------------------------------------------------------
# MODULE 2: SIGNATURE & WEBHOOK VERIFICATION (REPLAY-SAFE)
# ---------------------------------------------------------------------------
class VerifyPaymentP5In(BaseModel):
    razorpay_order_id: str
    razorpay_payment_id: str
    razorpay_signature: str


@router.post("/payments/verify")
async def verify_payment_p5(
    payload: VerifyPaymentP5In,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    """Strict server-side HMAC-SHA256 Razorpay payment signature verification."""
    pay = db.query(V2Payment).filter(V2Payment.gateway_order_id == payload.razorpay_order_id).first()
    if not pay:
        raise HTTPException(status_code=404, detail="Payment order not found.")
    tx = db.get(V2Transaction, pay.transaction_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Linked transaction not found.")
    _check_tx_ownership(db, tx, principal)

    if pay.status == "CAPTURED" and pay.signature_verified:
        return {"verified": True, "idempotent_replay": True, "payment": _payment_dict(pay, tx)}

    settings = get_settings()
    if not settings.razorpay_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET not configured. "
                "Cannot cryptographically verify payment signatures."
            ),
        )

    valid = verify_payment_signature(
        order_id=payload.razorpay_order_id,
        payment_id=payload.razorpay_payment_id,
        signature=payload.razorpay_signature,
    )
    if not valid:
        pay.status = "FAILED"
        pay.failure_reason = "Invalid HMAC-SHA256 signature."
        tx.status = "FAILED"
        db.add(
            AuditLog(
                actor=principal.email,
                actor_role=principal.role,
                action="PAYMENT_SIGNATURE_INVALID",
                entity_type="PAYMENT",
                entity_id=pay.gateway_order_id,
            )
        )
        db.commit()
        raise HTTPException(status_code=400, detail="Razorpay payment signature verification failed.")

    pay.gateway_payment_id = payload.razorpay_payment_id
    pay.signature_verified = True
    pay.status = "CAPTURED"
    pay.failure_reason = None
    tx.amount_paid = pay.amount
    tx.status = "PAID"
    tx.paid_at = _utcnow()
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="PAYMENT_SIGNATURE_VERIFIED",
            entity_type="PAYMENT",
            entity_id=pay.gateway_order_id,
            details={"payment_id": payload.razorpay_payment_id},
        )
    )
    db.commit()

    await ws_manager.broadcast("payment_verified", {"transaction_id": str(tx.id), "order_id": pay.gateway_order_id})
    return {"verified": True, "payment": _payment_dict(pay, tx)}


@router.post("/payments/webhook")
async def razorpay_webhook_p5(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None, alias="X-Razorpay-Signature"),
    x_razorpay_event_id: str | None = Header(default=None, alias="X-Razorpay-Event-Id"),
    db: Session = Depends(get_db),
):
    """Replay-safe Razorpay webhook receiver with HMAC-SHA256 signature verification."""
    raw = await request.body()
    if not verify_webhook_signature(raw, x_razorpay_signature):
        raise HTTPException(status_code=401, detail="Invalid or missing X-Razorpay-Signature.")

    body = json.loads(raw.decode("utf-8"))
    event_type = str(body.get("event") or "unknown")
    event_id = (x_razorpay_event_id or str(body.get("event_id") or "")).strip()
    if not event_id:
        import hashlib
        event_id = hashlib.sha256(raw).hexdigest()[:40]

    # Duplicate / replay prevention
    if db.query(WebhookEvent).filter(WebhookEvent.event_id == event_id).first():
        return {"status": "ignored_duplicate", "event_id": event_id}

    db.add(
        WebhookEvent(
            provider="RAZORPAY_TEST",
            event_id=event_id,
            event_type=event_type,
            signature_valid=True,
            payload_json=body,
        )
    )

    if event_type == "payment.captured":
        ent = body.get("payload", {}).get("payment", {}).get("entity", {})
        pay = db.query(V2Payment).filter(V2Payment.gateway_order_id == ent.get("order_id")).first()
        if pay:
            pay.webhook_verified = True
            pay.gateway_payment_id = ent.get("id")
            pay.status = "CAPTURED"
            tx = db.get(V2Transaction, pay.transaction_id)
            if tx and tx.status in {"CREATED", "PAYMENT_PENDING"}:
                tx.status = "PAID"
                tx.amount_paid = pay.amount
                tx.paid_at = _utcnow()
    elif event_type == "payment.failed":
        ent = body.get("payload", {}).get("payment", {}).get("entity", {})
        pay = db.query(V2Payment).filter(V2Payment.gateway_order_id == ent.get("order_id")).first()
        if pay and pay.status != "CAPTURED":
            pay.webhook_verified = True
            pay.status = "FAILED"
            pay.failure_reason = str(ent.get("error_description") or "Payment failed at gateway.")
            tx = db.get(V2Transaction, pay.transaction_id)
            if tx and tx.status == "PAYMENT_PENDING":
                tx.status = "FAILED"
    elif event_type == "refund.processed":
        ent = body.get("payload", {}).get("refund", {}).get("entity", {})
        ref = db.query(V2Refund).filter(V2Refund.gateway_refund_id == ent.get("id")).first()
        if ref:
            ref.status = "PROCESSED"
            ref.amount_processed = ref.amount_due
            ref.processed_at = _utcnow()
            tx = db.get(V2Transaction, ref.transaction_id)
            if tx:
                tx.refund_processed = ref.amount_due
    elif event_type == "refund.failed":
        ent = body.get("payload", {}).get("refund", {}).get("entity", {})
        ref = db.query(V2Refund).filter(V2Refund.gateway_refund_id == ent.get("id")).first()
        if ref:
            ref.status = "FAILED"
            ref.failure_reason = "Refund failed at payment provider webhook."

    db.commit()
    return {"status": "processed", "event_id": event_id, "event_type": event_type}


# ---------------------------------------------------------------------------
# MODULE 3: PAYMENT MANAGEMENT
# ---------------------------------------------------------------------------
@router.get("/payments")
def list_payments(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    q = db.query(V2Payment).options(joinedload(V2Payment.transaction))
    if status_filter and status_filter.upper() != "ALL":
        q = q.filter(V2Payment.status == status_filter.upper())
    rows = q.order_by(V2Payment.created_at.desc()).all()

    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        rows = [r for r in rows if r.transaction and r.transaction.user_id == local.id]

    return [_payment_dict(r, r.transaction) for r in rows]


@router.get("/payments/{payment_id}")
def get_payment(
    payment_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    p = db.query(V2Payment).options(joinedload(V2Payment.transaction)).filter(V2Payment.id == uuid.UUID(payment_id)).first()
    if not p:
        raise HTTPException(status_code=404, detail="Payment record not found.")
    if p.transaction:
        _check_tx_ownership(db, p.transaction, principal)
    return _payment_dict(p, p.transaction)


# ---------------------------------------------------------------------------
# MODULE 4 & 6: AUTOMATED BILLING FINALIZATION
# ---------------------------------------------------------------------------
class FinalizeBillingIn(BaseModel):
    allow_zero_delivery_refund: bool = False


@router.post("/billing/finalize/{transaction_id}")
def finalize_billing(
    transaction_id: str,
    body: FinalizeBillingIn | None = None,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    """Finalize billing strictly from verified SensorTelemetry rows."""
    allow_zero = bool(body.allow_zero_delivery_refund) if body else False
    tx = finalize_delivery_from_telemetry(
        db=db,
        tx_id=uuid.UUID(transaction_id),
        actor=principal.email,
        allow_zero_delivery_refund=allow_zero,
    )
    return {
        "transaction_id": str(tx.id),
        "status": tx.status,
        "delivered_litres": str(tx.delivered_litres),
        "amount_paid": str(tx.amount_paid),
        "actual_charge": str(tx.actual_charge),
        "refund_due": str(tx.refund_due),
        "refund_status": tx.refund.status if tx.refund else "NOT_ELIGIBLE",
        "sensor_verified": tx.sensor_verified,
        "completion_reason": tx.completion_reason,
    }


# ---------------------------------------------------------------------------
# MODULE 5: INTELLIGENT REFUND ENGINE (STRICT PROVIDER CONFIRMATION)
# ---------------------------------------------------------------------------
@router.get("/refunds")
def list_refunds_p5(
    status_filter: str | None = Query(default=None, alias="status"),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    q = db.query(V2Refund).options(joinedload(V2Refund.transaction))
    if status_filter and status_filter.upper() != "ALL":
        q = q.filter(V2Refund.status == status_filter.upper())
    rows = q.order_by(V2Refund.created_at.desc()).all()
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        rows = [r for r in rows if r.transaction and r.transaction.user_id == local.id]
    return [_refund_dict(r) for r in rows]


@router.get("/refunds/{refund_id}")
def get_refund_p5(
    refund_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    r = db.query(V2Refund).options(joinedload(V2Refund.transaction)).filter(V2Refund.id == uuid.UUID(refund_id)).first()
    if not r:
        raise HTTPException(status_code=404, detail="Refund record not found.")
    if r.transaction:
        _check_tx_ownership(db, r.transaction, principal)
    return _refund_dict(r)


@router.post("/refunds/{refund_id}/process")
def process_refund_strict(
    refund_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    """Execute idempotent refund via Razorpay Test Mode API ONLY.

    Strictly refuses to mark a refund PROCESSED without payment provider confirmation.
    """
    r = db.get(V2Refund, uuid.UUID(refund_id))
    if not r:
        raise HTTPException(status_code=404, detail="Refund record not found.")

    if r.status == "NOT_ELIGIBLE" or r.amount_due <= ZERO_MONEY:
        raise HTTPException(status_code=409, detail="This refund is NOT_ELIGIBLE (amount_due is 0.00).")
    if r.status == "PROCESSED":
        return {"idempotent_replay": True, "refund": _refund_dict(r)}

    settings = get_settings()
    if not settings.razorpay_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Razorpay Test Mode keys are not configured. "
                f"Refund stays in '{r.status}' status and is NOT marked PROCESSED without provider confirmation."
            ),
        )

    pay = db.get(V2Payment, r.payment_id) if r.payment_id else None
    if not pay or not pay.gateway_payment_id or pay.is_demo:
        raise HTTPException(
            status_code=409,
            detail="Cannot issue Razorpay refund for a demo/uncaptured payment.",
        )

    r.status = "PENDING"
    r.retry_count += 1
    r.last_attempted_at = _utcnow()
    db.commit()

    try:
        res = issue_razorpay_refund(
            payment_id=pay.gateway_payment_id,
            amount_inr=r.amount_due,
            idempotency_key=r.idempotency_key,
            reason=r.reason,
        )
        r.gateway_refund_id = res.refund_id
        r.status = "PROCESSED" if not res.is_demo else "FAILED"
        if r.status == "PROCESSED":
            r.amount_processed = res.amount
            r.processed_at = _utcnow()
            r.failure_reason = None
            tx = db.get(V2Transaction, r.transaction_id)
            if tx:
                tx.refund_processed = res.amount
    except Exception as exc:
        r.status = "FAILED"
        r.failure_reason = str(exc)[:300]
        tx = db.get(V2Transaction, r.transaction_id)
        if tx:
            db.add(
                FaultEvent(
                    machine_id=tx.machine_id,
                    transaction_id=tx.id,
                    fault_code="REFUND_FAILED",
                    severity="HIGH",
                    message=f"Refund processing failed for {tx.reference_code}: {exc}",
                    safe_shutdown_triggered=False,
                    is_simulated=tx.is_simulated,
                )
            )
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action=f"REFUND_{r.status}",
            entity_type="REFUND",
            entity_id=str(r.id),
            details={"amount_due": str(r.amount_due), "retry_count": r.retry_count},
        )
    )
    db.commit()
    db.refresh(r)
    return {"refund": _refund_dict(r)}


# ---------------------------------------------------------------------------
# MODULE 8: PAYMENT & REFUND ANALYTICS
# ---------------------------------------------------------------------------
@router.get("/analytics/payments")
def payment_refund_analytics(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    payments = db.query(V2Payment).all()
    refunds = db.query(V2Refund).all()
    webhooks_count = db.query(WebhookEvent).count()

    status_counts: dict[str, int] = {}
    for p in payments:
        status_counts[p.status] = status_counts.get(p.status, 0) + 1

    refund_counts: dict[str, int] = {}
    for r in refunds:
        refund_counts[r.status] = refund_counts.get(r.status, 0) + 1

    return {
        "total_payments": len(payments),
        "total_captured_inr": str(
            round_money(sum((p.amount for p in payments if p.status in {"CAPTURED", "DEMO_TEST_CAPTURED"}), ZERO_MONEY))
        ),
        "signature_verified_count": sum(1 for p in payments if p.signature_verified),
        "webhook_verified_count": sum(1 for p in payments if p.webhook_verified),
        "failed_payments_count": sum(1 for p in payments if p.status == "FAILED"),
        "payment_status_breakdown": status_counts,
        "total_refund_records": len(refunds),
        "total_refund_due_inr": str(round_money(sum((r.amount_due for r in refunds), ZERO_MONEY))),
        "total_refund_processed_inr": str(round_money(sum((r.amount_processed for r in refunds), ZERO_MONEY))),
        "failed_refunds_count": sum(1 for r in refunds if r.status == "FAILED"),
        "refund_status_breakdown": refund_counts,
        "webhooks_recorded": webhooks_count,
        "razorpay_configured": get_settings().razorpay_configured,
    }
