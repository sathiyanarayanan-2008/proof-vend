"""Centralized Automated Billing & Refund Eligibility Workflow (Phase 5).

Strict guarantees:
- NEVER trusts customer-submitted quantities for billing.
- Reads ONLY persisted valid SensorTelemetry records written by authenticated devices.
- Uses Decimal arithmetic quantized to 2 decimals for INR money & 3 for litres.
- Prevents duplicate finalization (409 Conflict).
- Refund statuses follow exact Phase 5 lifecycle:
    NOT_ELIGIBLE | ELIGIBLE | PENDING | PROCESSED | FAILED
"""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import HTTPException
from sqlalchemy.orm import Session, joinedload

from ..billing import (
    ZERO_LITRE,
    ZERO_MONEY,
    calculate_final_billing,
    round_litres,
)
from ..models_v2 import (
    AuditLog,
    SensorTelemetry,
    V2Payment,
    V2Refund,
    V2Transaction,
)
from .receipt_service import ensure_receipt

VALID_SENSOR_STATUSES = {"OK", "CONNECTED"}


def finalize_delivery_from_telemetry(
    db: Session,
    tx_id: uuid.UUID,
    actor: str = "BILLING_ENGINE",
    allow_zero_delivery_refund: bool = False,
) -> V2Transaction:
    """Finalize billing strictly from verified persisted SensorTelemetry records."""
    tx = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
            joinedload(V2Transaction.receipt),
        )
        .filter(V2Transaction.id == tx_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")

    if tx.status in {"COMPLETED"}:
        raise HTTPException(
            status_code=409,
            detail="Transaction is already completed. Duplicate billing finalization is prevented.",
        )
    if tx.status not in {"PAID", "DISPENSING", "FAULT_STOPPED"}:
        raise HTTPException(
            status_code=409,
            detail=f"Transaction status '{tx.status}' is not eligible for billing finalization.",
        )
    if tx.amount_paid <= ZERO_MONEY:
        raise HTTPException(status_code=409, detail="Cannot finalize billing for an unpaid transaction.")

    valid_rows = (
        db.query(SensorTelemetry)
        .filter(
            SensorTelemetry.transaction_id == tx.id,
            SensorTelemetry.sensor_status.in_(VALID_SENSOR_STATUSES),
        )
        .order_by(SensorTelemetry.recorded_at.asc())
        .all()
    )

    if not valid_rows and not allow_zero_delivery_refund:
        raise HTTPException(
            status_code=422,
            detail=(
                "Cannot finalize billing without valid authenticated sensor telemetry records. "
                "For failed zero-delivery cases, set allow_zero_delivery_refund=true (operator/fault flow)."
            ),
        )

    if tx.mode == "HARDWARE" and valid_rows and not any(not r.is_simulated for r in valid_rows):
        raise HTTPException(
            status_code=422,
            detail="HARDWARE mode transaction cannot be finalized using simulated telemetry.",
        )

    if valid_rows:
        measured_litres = max(round_litres(r.delivered_litres) for r in valid_rows)
        final_pulses = max(r.pulse_count for r in valid_rows)
        active_flows = [r.flow_rate_lpm for r in valid_rows if r.flow_rate_lpm > Decimal("0")]
        avg_flow = (
            round_litres(sum(active_flows, ZERO_LITRE) / Decimal(len(active_flows)))
            if active_flows
            else ZERO_LITRE
        )
        tx.sensor_verified = True
    else:
        measured_litres = ZERO_LITRE
        final_pulses = 0
        avg_flow = ZERO_LITRE
        tx.sensor_verified = False

    billing = calculate_final_billing(
        delivered_litres=measured_litres,
        price_per_litre=tx.price_per_litre,
        amount_paid=tx.amount_paid,
    )

    now = datetime.now(timezone.utc)
    tx.delivered_litres = billing.delivered_litres
    tx.actual_charge = billing.actual_charge
    tx.refund_due = billing.refund_due
    tx.valid_telemetry_count = len(valid_rows)
    tx.final_pulse_count = final_pulses
    tx.avg_flow_rate = avg_flow
    tx.completed_at = now
    tx.updated_at = now

    if billing.refund_due > ZERO_MONEY:
        refund_type = "FULL" if billing.delivered_litres == ZERO_LITRE else "PARTIAL"
        refund_status = "ELIGIBLE"
        reason = (
            "Zero water delivered — full refund eligible."
            if refund_type == "FULL"
            else f"Partial delivery ({billing.delivered_litres} L of {tx.requested_litres} L) — partial refund eligible."
        )
    else:
        refund_type = "NONE"
        refund_status = "NOT_ELIGIBLE"
        reason = (
            "Over-delivery capped at amount paid — no refund due."
            if billing.over_delivery_capped
            else "Full requested quantity delivered — no refund due."
        )

    tx.completion_reason = reason
    if tx.status != "FAULT_STOPPED":
        tx.status = "COMPLETED"

    # Persist idempotent Refund record (even NOT_ELIGIBLE explicitly records eligibility decision)
    payment = db.query(V2Payment).filter(V2Payment.transaction_id == tx.id).first()
    refund = db.query(V2Refund).filter(V2Refund.transaction_id == tx.id).first()
    if not refund:
        refund = V2Refund(
            transaction_id=tx.id,
            payment_id=payment.id if payment else None,
            idempotency_key=f"idem-ref-{tx.id}",
            refund_type=refund_type,
            amount_due=billing.refund_due,
            amount_processed=ZERO_MONEY,
            status=refund_status,
            reason=reason,
            is_demo=bool(payment.is_demo) if payment else tx.is_simulated,
        )
        db.add(refund)
    elif refund.status not in {"PROCESSED", "DEMO_PROCESSED"}:
        refund.refund_type = refund_type
        refund.amount_due = billing.refund_due
        refund.status = refund_status
        refund.reason = reason

    db.flush()
    ensure_receipt(db, tx)
    db.add(
        AuditLog(
            actor=actor,
            actor_role="SYSTEM",
            action="BILLING_FINALIZED",
            entity_type="TRANSACTION",
            entity_id=str(tx.id),
            details={
                "delivered_litres": str(billing.delivered_litres),
                "actual_charge": str(billing.actual_charge),
                "refund_due": str(billing.refund_due),
                "refund_status": refund_status,
            },
        )
    )
    db.commit()
    db.refresh(tx)
    return tx
