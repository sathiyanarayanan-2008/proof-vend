"""Phase 4 Operator Analytics, Faults, Machine Details, Transactions & CSV Export APIs.

All analytics are aggregated strictly from SQLAlchemy database records using
Decimal arithmetic. Simulation vs Hardware records are explicitly separated.
"""

from collections import defaultdict
import csv
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from io import StringIO
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from ..billing import ZERO_LITRE, ZERO_MONEY, round_litres, round_money
from ..database import get_db
from ..models_v2 import (
    FaultEvent,
    Machine,
    MachineCommand,
    SensorTelemetry,
    V2Device,
    V2Transaction,
    V2User,
)
from ..routers.machines import find_machine
from ..services.supabase_auth import AuthPrincipal, require_operator

router = APIRouter(prefix="/api", tags=["Operator Phase 4"])


def _period_key(dt: datetime, period: str) -> str:
    if period == "monthly":
        return dt.strftime("%Y-%m")
    if period == "weekly":
        iso_year, iso_week, _ = dt.isocalendar()
        return f"{iso_year}-W{iso_week:02d}"
    return dt.date().isoformat()


def _csv_response(filename: str, headers: list[str], rows: list[list]):
    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/analytics/revenue")
def analytics_revenue(
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Aggregate actual revenue, refunds due, and transaction counts by period."""
    txs = db.query(V2Transaction).all()
    buckets: dict[str, dict] = defaultdict(
        lambda: {
            "revenue": ZERO_MONEY,
            "refund_due": ZERO_MONEY,
            "refund_processed": ZERO_MONEY,
            "transactions": 0,
            "simulated_tx": 0,
            "hardware_tx": 0,
        }
    )

    for tx in txs:
        key = _period_key(tx.created_at, period)
        b = buckets[key]
        b["revenue"] += tx.actual_charge
        b["refund_due"] += tx.refund_due
        b["refund_processed"] += tx.refund_processed
        b["transactions"] += 1
        if tx.is_simulated:
            b["simulated_tx"] += 1
        else:
            b["hardware_tx"] += 1

    series = [
        {
            "period": key,
            "revenue": str(round_money(vals["revenue"])),
            "refund_due": str(round_money(vals["refund_due"])),
            "refund_processed": str(round_money(vals["refund_processed"])),
            "transactions": vals["transactions"],
            "simulated_transactions": vals["simulated_tx"],
            "hardware_transactions": vals["hardware_tx"],
        }
        for key, vals in sorted(buckets.items())
    ]
    return {"period": period, "series": series}


@router.get("/analytics/consumption")
def analytics_consumption(
    days: int = Query(default=14, ge=1, le=365),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Daily water consumption trends split by SIMULATION vs HARDWARE."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    txs = db.query(V2Transaction).filter(V2Transaction.created_at >= cutoff).all()
    buckets: dict[str, dict] = defaultdict(
        lambda: {"total": ZERO_LITRE, "simulated": ZERO_LITRE, "hardware": ZERO_LITRE, "count": 0}
    )

    for tx in txs:
        key = tx.created_at.date().isoformat()
        b = buckets[key]
        b["total"] += tx.delivered_litres
        if tx.is_simulated:
            b["simulated"] += tx.delivered_litres
        else:
            b["hardware"] += tx.delivered_litres
        b["count"] += 1

    series = [
        {
            "date": k,
            "total_litres": str(round_litres(v["total"])),
            "simulated_litres": str(round_litres(v["simulated"])),
            "hardware_litres": str(round_litres(v["hardware"])),
            "transactions": v["count"],
        }
        for k, v in sorted(buckets.items())
    ]
    return {"days": days, "series": series}


@router.get("/analytics/machines")
def analytics_machines(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Per-machine utilization, revenue, water delivered, faults, and connectivity."""
    machines = db.query(Machine).options(joinedload(Machine.device)).order_by(Machine.machine_code.asc()).all()
    txs = db.query(V2Transaction).all()
    faults = db.query(FaultEvent).all()

    result = []
    for m in machines:
        m_txs = [t for t in txs if t.machine_id == m.id]
        m_faults = [f for f in faults if f.machine_id == m.id]
        litres = round_litres(sum((t.delivered_litres for t in m_txs), ZERO_LITRE))
        rev = round_money(sum((t.actual_charge for t in m_txs), ZERO_MONEY))
        refund_due = round_money(sum((t.refund_due for t in m_txs), ZERO_MONEY))
        tank_pct = (
            float((m.tank_level_litres / m.tank_capacity_litres) * Decimal("100"))
            if m.tank_capacity_litres > 0
            else 0.0
        )
        result.append(
            {
                "id": str(m.id),
                "machine_code": m.machine_code,
                "name": m.name,
                "location": m.location,
                "operating_mode": m.operating_mode,
                "status": m.status,
                "is_enabled": m.is_enabled,
                "connection_status": m.device.connection_status if m.device else "UNLINKED",
                "pump_status": m.device.pump_status if m.device else "IDLE",
                "sensor_status": m.device.sensor_status if m.device else "DISCONNECTED",
                "tank_level_litres": str(m.tank_level_litres),
                "tank_capacity_litres": str(m.tank_capacity_litres),
                "tank_percent": round(tank_pct, 1),
                "transactions_count": len(m_txs),
                "litres_delivered": str(litres),
                "revenue_inr": str(rev),
                "refund_due_inr": str(refund_due),
                "open_faults": sum(1 for f in m_faults if not f.is_resolved),
                "total_faults": len(m_faults),
            }
        )
    return {"machines": result}


@router.get("/faults")
def list_faults_canonical(
    severity: str | None = Query(default=None),
    resolved: bool | None = Query(default=None),
    machine_id: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=200),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    q = db.query(FaultEvent)
    if severity:
        q = q.filter(FaultEvent.severity == severity.upper())
    if resolved is not None:
        q = q.filter(FaultEvent.is_resolved.is_(resolved))
    if machine_id:
        m = find_machine(db, machine_id)
        if m:
            q = q.filter(FaultEvent.machine_id == m.id)

    total = q.count()
    items = (
        q.order_by(FaultEvent.is_resolved.asc(), FaultEvent.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    machine_map = {m.id: m.machine_code for m in db.query(Machine).all()}
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": str(f.id),
                "machine_id": str(f.machine_id),
                "machine_code": machine_map.get(f.machine_id, "UNKNOWN"),
                "device_id": str(f.device_id) if f.device_id else None,
                "transaction_id": str(f.transaction_id) if f.transaction_id else None,
                "fault_code": f.fault_code,
                "severity": f.severity,
                "message": f.message,
                "safe_shutdown_triggered": f.safe_shutdown_triggered,
                "is_resolved": f.is_resolved,
                "is_simulated": f.is_simulated,
                "created_at": f.created_at.isoformat(),
                "resolved_at": f.resolved_at.isoformat() if f.resolved_at else None,
                "resolved_by": f.resolved_by,
            }
            for f in items
        ],
    }


@router.post("/faults/{fault_id}/resolve")
def resolve_fault_canonical(
    fault_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    f = db.get(FaultEvent, uuid.UUID(fault_id))
    if not f:
        raise HTTPException(status_code=404, detail="Fault event not found.")
    f.is_resolved = True
    f.resolved_at = datetime.now(timezone.utc)
    f.resolved_by = principal.email
    db.commit()
    return {"id": str(f.id), "is_resolved": True, "resolved_by": principal.email}


@router.get("/operator/transactions")
def list_operator_transactions(
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    mode: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=15, ge=1, le=200),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Server-side searchable, filterable & paginated transaction management."""
    q = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
        )
    )
    if status_filter and status_filter.upper() != "ALL":
        q = q.filter(V2Transaction.status == status_filter.upper())
    if mode and mode.upper() != "ALL":
        q = q.filter(V2Transaction.mode == mode.upper())

    all_rows = q.order_by(V2Transaction.created_at.desc()).all()
    user_map = {u.id: u.email for u in db.query(V2User).all()}

    if search and search.strip():
        needle = search.strip().lower()
        all_rows = [
            t
            for t in all_rows
            if needle in t.reference_code.lower()
            or needle in (t.machine.machine_code.lower() if t.machine else "")
            or needle in (user_map.get(t.user_id, "").lower() if t.user_id else "")
            or needle in t.status.lower()
        ]

    total = len(all_rows)
    start = (page - 1) * page_size
    sliced = all_rows[start : start + page_size]

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [
            {
                "id": str(t.id),
                "reference_code": t.reference_code,
                "customer_email": user_map.get(t.user_id, "Guest") if t.user_id else "Guest",
                "machine_id": str(t.machine_id),
                "machine_code": t.machine.machine_code if t.machine else "UNKNOWN",
                "mode": t.mode,
                "is_simulated": t.is_simulated,
                "requested_litres": str(t.requested_litres),
                "delivered_litres": str(t.delivered_litres),
                "estimated_amount": str(t.estimated_amount),
                "amount_paid": str(t.amount_paid),
                "actual_charge": str(t.actual_charge),
                "refund_due": str(t.refund_due),
                "refund_processed": str(t.refund_processed),
                "status": t.status,
                "payment_status": t.payment.status if t.payment else "UNPAID",
                "refund_status": t.refund.status if t.refund else "NONE",
                "created_at": t.created_at.isoformat(),
                "completed_at": t.completed_at.isoformat() if t.completed_at else None,
            }
            for t in sliced
        ],
    }


@router.get("/machines/{machine_id}/details")
def machine_full_details(
    machine_id: str,
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    m = find_machine(db, machine_id)
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")

    txs = (
        db.query(V2Transaction)
        .filter(V2Transaction.machine_id == m.id)
        .order_by(V2Transaction.created_at.desc())
        .limit(50)
        .all()
    )
    telemetry = (
        db.query(SensorTelemetry)
        .filter(SensorTelemetry.machine_id == m.id)
        .order_by(SensorTelemetry.recorded_at.desc())
        .limit(40)
        .all()
    )
    faults = (
        db.query(FaultEvent)
        .filter(FaultEvent.machine_id == m.id)
        .order_by(FaultEvent.created_at.desc())
        .limit(30)
        .all()
    )
    commands = (
        db.query(MachineCommand)
        .filter(MachineCommand.machine_id == m.id)
        .order_by(MachineCommand.created_at.desc())
        .limit(20)
        .all()
    )

    total_litres = round_litres(sum((t.delivered_litres for t in txs), ZERO_LITRE))
    total_revenue = round_money(sum((t.actual_charge for t in txs), ZERO_MONEY))

    return {
        "machine": {
            "id": str(m.id),
            "machine_code": m.machine_code,
            "name": m.name,
            "location": m.location,
            "qr_token": m.qr_token,
            "operating_mode": m.operating_mode,
            "status": m.status,
            "is_enabled": m.is_enabled,
            "price_per_litre": str(m.price_per_litre),
            "tank_level_litres": str(m.tank_level_litres),
            "tank_capacity_litres": str(m.tank_capacity_litres),
            "pulses_per_litre": m.pulses_per_litre,
            "calibration_factor": str(m.calibration_factor),
            "device": {
                "id": str(m.device.id),
                "device_uid": m.device.device_uid,
                "hardware_model": m.device.hardware_model,
                "firmware_version": m.device.firmware_version,
                "connection_status": m.device.connection_status,
                "sensor_status": m.device.sensor_status,
                "pump_status": m.device.pump_status,
                "hardware_verified": m.device.hardware_verified,
                "current_flow_rate": str(m.device.current_flow_rate),
                "last_pulse_count": m.device.last_pulse_count,
                "last_heartbeat_at": m.device.last_heartbeat_at.isoformat() if m.device.last_heartbeat_at else None,
                "rssi_dbm": m.device.rssi_dbm,
                "is_simulated": m.device.is_simulated,
            }
            if m.device
            else None,
        },
        "summary": {
            "total_transactions": len(txs),
            "total_litres_delivered": str(total_litres),
            "total_revenue_inr": str(total_revenue),
            "open_faults": sum(1 for f in faults if not f.is_resolved),
        },
        "transactions": [
            {
                "id": str(t.id),
                "reference_code": t.reference_code,
                "status": t.status,
                "requested_litres": str(t.requested_litres),
                "delivered_litres": str(t.delivered_litres),
                "actual_charge": str(t.actual_charge),
                "refund_due": str(t.refund_due),
                "is_simulated": t.is_simulated,
                "created_at": t.created_at.isoformat(),
            }
            for t in txs
        ],
        "telemetry_history": [
            {
                "id": str(r.id),
                "delivered_litres": str(r.delivered_litres),
                "flow_rate_lpm": str(r.flow_rate_lpm),
                "pulse_count": r.pulse_count,
                "pump_status": r.pump_status,
                "sensor_status": r.sensor_status,
                "is_simulated": r.is_simulated,
                "source": r.source,
                "recorded_at": r.recorded_at.isoformat(),
            }
            for r in telemetry
        ],
        "fault_history": [
            {
                "id": str(f.id),
                "fault_code": f.fault_code,
                "severity": f.severity,
                "message": f.message,
                "safe_shutdown_triggered": f.safe_shutdown_triggered,
                "is_resolved": f.is_resolved,
                "created_at": f.created_at.isoformat(),
            }
            for f in faults
        ],
        "command_history": [
            {
                "id": str(c.id),
                "command_type": c.command_type,
                "status": c.status,
                "issued_by": c.issued_by,
                "ack_message": c.ack_message,
                "created_at": c.created_at.isoformat(),
                "acknowledged_at": c.acknowledged_at.isoformat() if c.acknowledged_at else None,
            }
            for c in commands
        ],
    }


@router.get("/exports/transactions.csv")
def export_transactions_csv(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    rows_db = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine), joinedload(V2Transaction.payment), joinedload(V2Transaction.refund))
        .order_by(V2Transaction.created_at.desc())
        .all()
    )
    user_map = {u.id: u.email for u in db.query(V2User).all()}
    headers = [
        "transaction_id",
        "reference_code",
        "customer_email",
        "machine_code",
        "mode",
        "is_simulated",
        "status",
        "requested_litres",
        "delivered_litres",
        "amount_paid",
        "actual_charge",
        "refund_due",
        "refund_processed",
        "payment_status",
        "refund_status",
        "created_at",
    ]
    rows = [
        [
            str(t.id),
            t.reference_code,
            user_map.get(t.user_id, "Guest") if t.user_id else "Guest",
            t.machine.machine_code if t.machine else "",
            t.mode,
            t.is_simulated,
            t.status,
            str(t.requested_litres),
            str(t.delivered_litres),
            str(t.amount_paid),
            str(t.actual_charge),
            str(t.refund_due),
            str(t.refund_processed),
            t.payment.status if t.payment else "UNPAID",
            t.refund.status if t.refund else "NONE",
            t.created_at.isoformat(),
        ]
        for t in rows_db
    ]
    return _csv_response("proofvend_transactions.csv", headers, rows)


@router.get("/exports/analytics.csv")
def export_analytics_csv(
    period: str = Query(default="daily", pattern="^(daily|weekly|monthly)$"),
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    data = analytics_revenue(period=period, db=db, _op=_op)
    headers = [
        "period",
        "transactions",
        "simulated_transactions",
        "hardware_transactions",
        "revenue_inr",
        "refund_due_inr",
        "refund_processed_inr",
    ]
    rows = [
        [
            item["period"],
            item["transactions"],
            item["simulated_transactions"],
            item["hardware_transactions"],
            item["revenue"],
            item["refund_due"],
            item["refund_processed"],
        ]
        for item in data["series"]
    ]
    return _csv_response(f"proofvend_analytics_{period}.csv", headers, rows)


@router.get("/exports/machines.csv")
def export_machines_csv(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    data = analytics_machines(db=db, _op=_op)
    headers = [
        "machine_id",
        "machine_code",
        "name",
        "location",
        "operating_mode",
        "status",
        "connection_status",
        "pump_status",
        "sensor_status",
        "tank_level_litres",
        "tank_capacity_litres",
        "transactions_count",
        "litres_delivered",
        "revenue_inr",
        "refund_due_inr",
        "open_faults",
    ]
    rows = [
        [
            m["id"],
            m["machine_code"],
            m["name"],
            m["location"],
            m["operating_mode"],
            m["status"],
            m["connection_status"],
            m["pump_status"],
            m["sensor_status"],
            m["tank_level_litres"],
            m["tank_capacity_litres"],
            m["transactions_count"],
            m["litres_delivered"],
            m["revenue_inr"],
            m["refund_due_inr"],
            m["open_faults"],
        ]
        for m in data["machines"]
    ]
    return _csv_response("proofvend_machines_report.csv", headers, rows)
