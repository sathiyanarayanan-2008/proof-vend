"""System health and analytics overview routes (/api/health, /api/analytics/overview)."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from ..billing import ZERO_LITRE, ZERO_MONEY, round_litres, round_money
from ..config import get_settings
from ..database import check_db_connection, get_db
from ..models_v2 import FaultEvent, Machine, V2Device, V2Refund, V2Transaction
from ..services.mqtt_service import mqtt_service
from ..websocket import ws_manager

router = APIRouter(prefix="/api", tags=["System"])


@router.get("/health")
def health_check():
    settings = get_settings()
    db_ok, db_info = check_db_connection()
    payload = {
        "status": "ok" if db_ok else "degraded",
        "service": settings.app_name,
        "version": "2.0.0",
        "environment": settings.environment,
        "database": {
            "connected": db_ok,
            "engine": db_info if db_ok else "error",
            "error": None if db_ok else db_info,
        },
        "auth": {
            "supabase_url_configured": bool(settings.supabase_url.strip()),
            "supabase_jwt_configured": settings.supabase_auth_configured,
            "auth_dev_mode": settings.auth_dev_mode,
        },
        "payments": {
            "mode": "RAZORPAY_TEST" if settings.razorpay_configured else "UNCONFIGURED_DEMO_FALLBACK",
        },
        "payment_mode": "RAZORPAY_TEST" if settings.razorpay_configured else "DEMO_PAYMENT_MODE",
        "mqtt": {
            "enabled": settings.mqtt_enabled,
            "connected": mqtt_service.connected,
        },
        "websocket_clients": ws_manager.connection_count,
        "price_per_litre": str(settings.default_price_per_litre),
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    return JSONResponse(status_code=200 if db_ok else 503, content=payload)


@router.get("/analytics/overview")
def analytics_overview(db: Session = Depends(get_db)):
    machines = db.query(Machine).all()
    devices = db.query(V2Device).all()
    txs = db.query(V2Transaction).all()
    refunds = db.query(V2Refund).all()
    faults = db.query(FaultEvent).all()

    total_water = round_litres(sum((t.delivered_litres for t in txs), ZERO_LITRE))
    total_revenue = round_money(sum((t.actual_charge for t in txs), ZERO_MONEY))
    total_collected = round_money(sum((t.amount_paid for t in txs), ZERO_MONEY))
    total_refunds_due = round_money(
        sum((max(ZERO_MONEY, r.amount_due - r.amount_processed) for r in refunds), ZERO_MONEY)
    )
    total_refunds_processed = round_money(sum((r.amount_processed for r in refunds), ZERO_MONEY))

    return {
        "total_machines": len(machines),
        "active_machines": sum(1 for m in machines if m.status in {"AVAILABLE", "DISPENSING"}),
        "offline_machines": sum(1 for m in machines if m.status in {"OFFLINE", "DISABLED", "FAULT_LOCKED"}),
        "total_devices": len(devices),
        "online_devices": sum(1 for d in devices if d.connection_status == "ONLINE"),
        "hardware_verified_devices": sum(1 for d in devices if d.hardware_verified),
        "total_transactions": len(txs),
        "completed_transactions": sum(1 for t in txs if t.status == "COMPLETED"),
        "active_transactions": sum(1 for t in txs if t.status in {"CREATED", "PAYMENT_PENDING", "PAID", "DISPENSING"}),
        "total_water_delivered_litres": str(total_water),
        "total_revenue": str(total_revenue),
        "total_amount_collected": str(total_collected),
        "total_refunds_due": str(total_refunds_due),
        "total_refunds_processed": str(total_refunds_processed),
        "open_faults": sum(1 for f in faults if not f.is_resolved),
        "critical_faults": sum(1 for f in faults if not f.is_resolved and f.severity == "CRITICAL"),
        "simulated_transactions": sum(1 for t in txs if t.is_simulated),
        "hardware_transactions": sum(1 for t in txs if not t.is_simulated),
    }
