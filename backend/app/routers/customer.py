"""Customer-scoped dashboard API routes (strictly authenticated & ownership-filtered)."""

from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session, joinedload

from ..billing import ZERO_LITRE, ZERO_MONEY, round_litres, round_money
from ..database import get_db
from ..models_v2 import V2Transaction
from ..services.supabase_auth import AuthPrincipal, require_authenticated, sync_local_user

router = APIRouter(prefix="/api/customer", tags=["Customer"])


@router.get("/dashboard")
def customer_dashboard(
    principal: AuthPrincipal = Depends(require_authenticated),
    db: Session = Depends(get_db),
):
    """Return server-computed statistics strictly owned by the authenticated customer."""
    user = sync_local_user(db, principal)
    txs = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
            joinedload(V2Transaction.receipt),
        )
        .filter(V2Transaction.user_id == user.id)
        .order_by(V2Transaction.created_at.desc())
        .all()
    )

    total_litres = round_litres(sum((t.delivered_litres for t in txs), ZERO_LITRE))
    total_spent = round_money(sum((t.actual_charge for t in txs), ZERO_MONEY))
    total_refund_due = round_money(
        sum((max(ZERO_MONEY, t.refund_due - t.refund_processed) for t in txs), ZERO_MONEY)
    )
    active = next(
        (t for t in txs if t.status in {"CREATED", "PAYMENT_PENDING", "PAID", "DISPENSING"}),
        None,
    )

    def _serialize(t: V2Transaction) -> dict:
        return {
            "id": str(t.id),
            "reference_code": t.reference_code,
            "machine_id": str(t.machine_id),
            "machine_code": t.machine.machine_code if t.machine else None,
            "machine_name": t.machine.name if t.machine else None,
            "requested_litres": str(t.requested_litres),
            "delivered_litres": str(t.delivered_litres),
            "estimated_amount": str(t.estimated_amount),
            "actual_charge": str(t.actual_charge),
            "refund_due": str(t.refund_due),
            "status": t.status,
            "payment_status": t.payment.status if t.payment else "UNPAID",
            "refund_status": t.refund.status if t.refund else "NONE",
            "has_receipt": t.receipt is not None,
            "created_at": t.created_at.isoformat(),
        }

    return {
        "user": {
            "id": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "phone": user.phone,
            "role": user.role,
        },
        "stats": {
            "total_purchases": len(txs),
            "total_litres_consumed": str(total_litres),
            "total_actual_charge": str(total_spent),
            "total_refund_due": str(total_refund_due),
        },
        "active_transaction": _serialize(active) if active else None,
        "recent_transactions": [_serialize(t) for t in txs[:8]],
    }
