"""Phase 7 Fault Management & Digital Service Receipt / Public Verification APIs."""

import csv
from datetime import datetime, timezone
from io import StringIO
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ..database import get_db
from ..models_v2 import (
    AuditLog,
    FaultEvent,
    Machine,
    Receipt,
    ReceiptVerification,
    V2Transaction,
)
from ..routers.machines import find_machine
from ..services.receipt_service import build_receipt_pdf, compute_integrity_hash, ensure_receipt
from ..services.supabase_auth import AuthPrincipal, require_authenticated, require_operator, sync_local_user

router = APIRouter(prefix="/api", tags=["Phase 7 Faults & Receipts"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fault_dict(f: FaultEvent, machine_code: str = "UNKNOWN") -> dict:
    return {
        "id": str(f.id),
        "machine_id": str(f.machine_id),
        "machine_code": machine_code,
        "device_id": str(f.device_id) if f.device_id else None,
        "transaction_id": str(f.transaction_id) if f.transaction_id else None,
        "fault_code": f.fault_code,
        "severity": f.severity,
        "status": f.status or ("RESOLVED" if f.is_resolved else "OPEN"),
        "message": f.message,
        "safe_shutdown_triggered": f.safe_shutdown_triggered,
        "stop_command_dispatched": f.stop_command_dispatched,
        "is_resolved": f.is_resolved,
        "is_simulated": f.is_simulated,
        "created_at": f.created_at.isoformat(),
        "acknowledged_at": f.acknowledged_at.isoformat() if f.acknowledged_at else None,
        "acknowledged_by": f.acknowledged_by,
        "resolved_at": f.resolved_at.isoformat() if f.resolved_at else None,
        "resolved_by": f.resolved_by,
        "resolution_notes": f.resolution_notes,
    }


def _receipt_dict(r: Receipt, tx: V2Transaction | None = None) -> dict:
    return {
        "id": str(r.id),
        "receipt_number": r.receipt_number,
        "transaction_id": str(r.transaction_id),
        "reference_code": tx.reference_code if tx else None,
        "machine_code": r.machine_code,
        "device_uid": r.device_uid,
        "customer_email": r.customer_email,
        "payment_id": str(tx.payment.id) if (tx and tx.payment) else None,
        "requested_litres": str(r.requested_litres),
        "delivered_litres": str(r.delivered_litres),
        "price_per_litre": str(r.price_per_litre),
        "amount_paid": str(r.amount_paid),
        "actual_charge": str(r.actual_charge),
        "refund_amount": str(r.refund_amount),
        "refund_status": r.refund_status,
        "verification_status": r.verification_status,
        "sensor_verified": r.sensor_verified,
        "sensor_source": r.sensor_source,
        "integrity_hash": r.integrity_hash,
        "delivery_started_at": r.delivery_started_at.isoformat() if r.delivery_started_at else None,
        "delivery_completed_at": r.delivery_completed_at.isoformat() if r.delivery_completed_at else None,
        "fault_summary": r.fault_summary,
        "issued_at": r.issued_at.isoformat(),
        "is_simulated": tx.is_simulated if tx else (r.sensor_source == "SIMULATED_TELEMETRY"),
    }


def _find_receipt(db: Session, identifier: str) -> Receipt | None:
    q = db.query(Receipt)
    found = q.filter(Receipt.receipt_number == identifier.strip().upper()).first()
    if found:
        return found
    try:
        uid = uuid.UUID(identifier)
        found = q.filter((Receipt.id == uid) | (Receipt.transaction_id == uid)).first()
        if found:
            return found
    except ValueError:
        pass
    return None


# ---------------------------------------------------------------------------
# FAULT LIFECYCLE (OPEN -> ACKNOWLEDGED -> RESOLVED)
# ---------------------------------------------------------------------------
@router.get("/phase7/faults")
def list_faults_phase7(
    severity: str | None = Query(default=None),
    fault_status: str | None = Query(default=None, alias="status"),
    machine_id: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    all_faults = db.query(FaultEvent).all()
    summary = {
        "total": len(all_faults),
        "open": sum(1 for f in all_faults if not f.is_resolved and (f.status or "OPEN") == "OPEN"),
        "acknowledged": sum(1 for f in all_faults if not f.is_resolved and f.status == "ACKNOWLEDGED"),
        "critical": sum(1 for f in all_faults if not f.is_resolved and f.severity == "CRITICAL"),
        "resolved": sum(1 for f in all_faults if f.is_resolved),
    }

    q = db.query(FaultEvent)
    if severity and severity.upper() != "ALL":
        q = q.filter(FaultEvent.severity == severity.upper())
    if fault_status and fault_status.upper() != "ALL":
        if fault_status.upper() == "RESOLVED":
            q = q.filter(FaultEvent.is_resolved.is_(True))
        else:
            q = q.filter(FaultEvent.status == fault_status.upper(), FaultEvent.is_resolved.is_(False))
    if machine_id and machine_id.upper() != "ALL":
        m = find_machine(db, machine_id)
        if m:
            q = q.filter(FaultEvent.machine_id == m.id)
    if date_from:
        try:
            q = q.filter(FaultEvent.created_at >= datetime.fromisoformat(date_from))
        except ValueError:
            pass
    if date_to:
        try:
            q = q.filter(FaultEvent.created_at <= datetime.fromisoformat(date_to))
        except ValueError:
            pass

    rows = q.order_by(FaultEvent.is_resolved.asc(), FaultEvent.created_at.desc()).all()
    mmap = {m.id: m.machine_code for m in db.query(Machine).all()}
    return {"summary": summary, "items": [_fault_dict(f, mmap.get(f.machine_id, "UNKNOWN")) for f in rows]}


@router.post("/phase7/faults/{fault_id}/acknowledge")
def acknowledge_fault(
    fault_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    f = db.get(FaultEvent, uuid.UUID(fault_id))
    if not f:
        raise HTTPException(status_code=404, detail="Fault not found.")
    if f.is_resolved:
        raise HTTPException(status_code=409, detail="Cannot acknowledge an already resolved fault.")
    f.status = "ACKNOWLEDGED"
    f.acknowledged_at = _utcnow()
    f.acknowledged_by = principal.email
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="FAULT_ACKNOWLEDGED",
            entity_type="FAULT",
            entity_id=str(f.id),
            details={"fault_code": f.fault_code},
        )
    )
    db.commit()
    m = db.get(Machine, f.machine_id)
    return _fault_dict(f, m.machine_code if m else "UNKNOWN")


class ResolveFaultIn(BaseModel):
    resolution_notes: str = Field(min_length=3, max_length=500)


@router.post("/phase7/faults/{fault_id}/resolve")
def resolve_fault_with_notes(
    fault_id: str,
    body: ResolveFaultIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    f = db.get(FaultEvent, uuid.UUID(fault_id))
    if not f:
        raise HTTPException(status_code=404, detail="Fault not found.")
    f.status = "RESOLVED"
    f.is_resolved = True
    f.resolved_at = _utcnow()
    f.resolved_by = principal.email
    f.resolution_notes = body.resolution_notes.strip()
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="FAULT_RESOLVED",
            entity_type="FAULT",
            entity_id=str(f.id),
            details={"fault_code": f.fault_code, "notes": f.resolution_notes},
        )
    )
    db.commit()
    m = db.get(Machine, f.machine_id)
    return _fault_dict(f, m.machine_code if m else "UNKNOWN")


# ---------------------------------------------------------------------------
# DIGITAL SERVICE RECEIPTS & PUBLIC VERIFICATION
# ---------------------------------------------------------------------------
@router.post("/receipts/generate/{transaction_id}", status_code=status.HTTP_201_CREATED)
def generate_receipt(
    transaction_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine), joinedload(V2Transaction.payment), joinedload(V2Transaction.refund))
        .filter(V2Transaction.id == uuid.UUID(transaction_id))
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you do not own this transaction.")

    receipt = ensure_receipt(db, tx, customer_email=principal.email if tx.user_id else None)
    db.commit()
    return _receipt_dict(receipt, tx)


@router.get("/receipts/verify/{receipt_number}")
def verify_receipt_public(receipt_number: str, db: Session = Depends(get_db)):
    """PUBLIC privacy-safe receipt verification endpoint.

    NEVER exposes customer email, phone, user_id, or payment secrets!
    Recomputes SHA-256 integrity hash and logs a ReceiptVerification audit record.
    """
    r = db.query(Receipt).filter(Receipt.receipt_number == receipt_number.strip().upper()).first()
    if not r:
        raise HTTPException(status_code=404, detail="Receipt number not found.")
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.payment), joinedload(V2Transaction.refund))
        .filter(V2Transaction.id == r.transaction_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Associated transaction missing.")

    expected_hash = compute_integrity_hash(
        r.receipt_number,
        str(r.transaction_id),
        r.machine_code,
        r.delivered_litres,
        r.amount_paid,
        r.actual_charge,
        r.refund_amount,
        r.verification_status,
        r.sensor_source,
    )
    integrity_match = bool(r.integrity_hash and r.integrity_hash == expected_hash)
    payment_verified = bool(
        tx.payment and (tx.payment.signature_verified or tx.payment.webhook_verified)
    )
    phys_sensor_verified = bool(r.sensor_verified and not tx.is_simulated)
    verified_ok = bool(integrity_match and r.verification_status == "VERIFIED" and phys_sensor_verified)

    db.add(
        ReceiptVerification(
            receipt_id=r.id,
            receipt_number=r.receipt_number,
            verified_ok=verified_ok,
            integrity_match=integrity_match,
            payment_verified=payment_verified,
            sensor_verified=phys_sensor_verified,
            verification_status=r.verification_status,
        )
    )
    db.commit()

    # SAFE public fields only — NO customer PII, NO secrets!
    return {
        "receipt_number": r.receipt_number,
        "verification_status": r.verification_status,
        "physically_verified": verified_ok,
        "integrity_hash_valid": integrity_match,
        "payment_verified": payment_verified,
        "sensor_source": r.sensor_source,
        "is_simulated": tx.is_simulated,
        "machine_code": r.machine_code,
        "requested_litres": str(r.requested_litres),
        "delivered_litres": str(r.delivered_litres),
        "actual_charge": str(r.actual_charge),
        "refund_amount": str(r.refund_amount),
        "refund_status": r.refund_status,
        "has_faults": bool(r.fault_summary),
        "issued_at": r.issued_at.isoformat(),
        "checked_at": _utcnow().isoformat(),
    }


@router.get("/receipts")
def list_receipts(
    search: str | None = Query(default=None),
    machine_code: str | None = Query(default=None),
    verification_status: str | None = Query(default=None),
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    q = db.query(Receipt).options(joinedload(Receipt.transaction).joinedload(V2Transaction.payment))
    if machine_code and machine_code.upper() != "ALL":
        q = q.filter(Receipt.machine_code == machine_code.upper())
    if verification_status and verification_status.upper() != "ALL":
        q = q.filter(Receipt.verification_status == verification_status.upper())

    rows = q.order_by(Receipt.issued_at.desc()).all()

    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        rows = [r for r in rows if r.transaction and r.transaction.user_id == local.id]

    if search and search.strip():
        needle = search.strip().lower()
        rows = [
            r
            for r in rows
            if needle in r.receipt_number.lower()
            or needle in r.machine_code.lower()
            or needle in (r.transaction.reference_code.lower() if r.transaction else "")
        ]

    return [_receipt_dict(r, r.transaction) for r in rows]


@router.get("/receipts/{identifier}")
def get_receipt_detail(
    identifier: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    r = _find_receipt(db, identifier)
    if not r:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.payment), joinedload(V2Transaction.refund))
        .filter(V2Transaction.id == r.transaction_id)
        .first()
    )
    if principal.role not in {"OPERATOR", "ADMIN"} and tx:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you can only view your own receipts.")
    return _receipt_dict(r, tx)


@router.get("/receipts/{identifier}/pdf")
def download_receipt_pdf_p7(
    identifier: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    r = _find_receipt(db, identifier)
    if not r:
        raise HTTPException(status_code=404, detail="Receipt not found.")
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine), joinedload(V2Transaction.payment), joinedload(V2Transaction.refund))
        .filter(V2Transaction.id == r.transaction_id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction missing.")
    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you can only download your own receipt PDF.")

    pdf_bytes = build_receipt_pdf(r, tx)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{r.receipt_number}.pdf"'},
    )


@router.get("/exports/receipts.csv")
def export_receipts_csv(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    rows_db = db.query(Receipt).options(joinedload(Receipt.transaction)).order_by(Receipt.issued_at.desc()).all()
    buf = StringIO()
    w = csv.writer(buf)
    w.writerow(
        [
            "receipt_number",
            "transaction_id",
            "machine_code",
            "verification_status",
            "sensor_source",
            "requested_litres",
            "delivered_litres",
            "amount_paid",
            "actual_charge",
            "refund_amount",
            "refund_status",
            "integrity_hash",
            "issued_at",
        ]
    )
    for r in rows_db:
        w.writerow(
            [
                r.receipt_number,
                str(r.transaction_id),
                r.machine_code,
                r.verification_status,
                r.sensor_source,
                str(r.requested_litres),
                str(r.delivered_litres),
                str(r.amount_paid),
                str(r.actual_charge),
                str(r.refund_amount),
                r.refund_status,
                r.integrity_hash or "",
                r.issued_at.isoformat(),
            ]
        )
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="proofvend_receipts.csv"'},
    )
