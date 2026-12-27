"""ProofVend 2.0 Complete Modular API Router (/api/v2/*).

Covers all 8 core modules:
- Module 01: Smart QR Access (verify, QR PNG generation, machine CRUD/disable)
- Module 02: Digital Payment Engine (Razorpay Test Mode order, HMAC verify, webhook)
- Module 03: IoT Device Controller (register, heartbeat, commands, ACK, MQTT publish)
- Module 04: Physical Delivery Verification (calibrated pulse telemetry, non-sim HW enforcement)
- Module 05: Intelligent Refund Engine (Decimal math, full/partial, idempotent refund execution)
- Module 06: Fault Detection & Safe Shutdown (7 fault detectors + simulation fault injector)
- Module 07: Digital Service Receipt (persistent JSON + downloadable ReportLab PDF)
- Module 08: Operator Dashboard (RBAC-protected stats, machines, faults, refunds, audit logs)
"""

from datetime import datetime, timezone
from decimal import Decimal
from io import BytesIO
import json
import uuid

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
import qrcode
from sqlalchemy.orm import Session, joinedload

from ..billing import (
    BillingError,
    ZERO_LITRE,
    ZERO_MONEY,
    calculate_estimated_amount,
    calculate_final_billing,
    round_litres,
    round_money,
)
from ..config import get_settings
from ..database import get_db
from ..models_v2 import (
    AuditLog,
    FaultEvent,
    Machine,
    MachineCommand,
    Receipt,
    SensorTelemetry,
    V2Device,
    V2Payment,
    V2Refund,
    V2Transaction,
    V2User,
)
from ..security import extract_device_key, hash_api_key, verify_api_key
from ..services.fault_engine import evaluate_telemetry_faults, trigger_safe_shutdown
from ..services.mqtt_service import mqtt_service
from ..services.razorpay_service import (
    create_razorpay_order,
    issue_razorpay_refund,
    verify_payment_signature,
    verify_webhook_signature,
)
from ..services.receipt_service import build_receipt_pdf, ensure_receipt
from ..services.supabase_auth import AuthPrincipal, require_operator
from ..websocket import ws_manager

router = APIRouter(prefix="/api/v2", tags=["ProofVend 2.0"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _audit(
    db: Session,
    actor: str,
    role: str,
    action: str,
    entity_type: str,
    entity_id: str,
    details: dict | None = None,
) -> None:
    db.add(
        AuditLog(
            actor=actor,
            actor_role=role,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id),
            details=details,
        )
    )


def _machine_dict(m: Machine) -> dict:
    d = m.device
    return {
        "id": str(m.id),
        "machine_code": m.machine_code,
        "name": m.name,
        "location": m.location,
        "qr_token": m.qr_token,
        "operating_mode": m.operating_mode,
        "status": m.status,
        "is_enabled": m.is_enabled,
        "price_per_litre": str(m.price_per_litre),
        "tank_capacity_litres": str(m.tank_capacity_litres),
        "tank_level_litres": str(m.tank_level_litres),
        "pulses_per_litre": m.pulses_per_litre,
        "calibration_factor": str(m.calibration_factor),
        "device": {
            "id": str(d.id),
            "device_uid": d.device_uid,
            "hardware_model": d.hardware_model,
            "firmware_version": d.firmware_version,
            "mqtt_client_id": d.mqtt_client_id,
            "connection_status": d.connection_status,
            "sensor_status": d.sensor_status,
            "pump_status": d.pump_status,
            "hardware_verified": d.hardware_verified,
            "current_flow_rate": str(d.current_flow_rate),
            "last_pulse_count": d.last_pulse_count,
            "last_heartbeat_at": d.last_heartbeat_at.isoformat() if d.last_heartbeat_at else None,
            "rssi_dbm": d.rssi_dbm,
            "is_simulated": d.is_simulated,
        }
        if d
        else None,
        "created_at": m.created_at.isoformat(),
        "updated_at": m.updated_at.isoformat(),
    }


def _tx_dict(tx: V2Transaction) -> dict:
    return {
        "id": str(tx.id),
        "reference_code": tx.reference_code,
        "machine_id": str(tx.machine_id),
        "machine_code": tx.machine.machine_code if tx.machine else None,
        "machine_name": tx.machine.name if tx.machine else None,
        "status": tx.status,
        "mode": tx.mode,
        "is_simulated": tx.is_simulated,
        "requested_litres": str(tx.requested_litres),
        "delivered_litres": str(tx.delivered_litres),
        "price_per_litre": str(tx.price_per_litre),
        "estimated_amount": str(tx.estimated_amount),
        "amount_paid": str(tx.amount_paid),
        "actual_charge": str(tx.actual_charge),
        "refund_due": str(tx.refund_due),
        "refund_processed": str(tx.refund_processed),
        "sensor_verified": tx.sensor_verified,
        "valid_telemetry_count": tx.valid_telemetry_count,
        "final_pulse_count": tx.final_pulse_count,
        "avg_flow_rate": str(tx.avg_flow_rate),
        "completion_reason": tx.completion_reason,
        "payment": {
            "id": str(tx.payment.id),
            "provider": tx.payment.provider,
            "gateway_order_id": tx.payment.gateway_order_id,
            "gateway_payment_id": tx.payment.gateway_payment_id,
            "signature_verified": tx.payment.signature_verified,
            "webhook_verified": tx.payment.webhook_verified,
            "status": tx.payment.status,
            "amount": str(tx.payment.amount),
            "is_demo": tx.payment.is_demo,
        }
        if tx.payment
        else None,
        "refund": {
            "id": str(tx.refund.id),
            "refund_type": tx.refund.refund_type,
            "amount_due": str(tx.refund.amount_due),
            "amount_processed": str(tx.refund.amount_processed),
            "status": tx.refund.status,
            "gateway_refund_id": tx.refund.gateway_refund_id,
            "reason": tx.refund.reason,
            "is_demo": tx.refund.is_demo,
            "processed_at": tx.refund.processed_at.isoformat() if tx.refund.processed_at else None,
        }
        if tx.refund
        else None,
        "receipt": {
            "id": str(tx.receipt.id),
            "receipt_number": tx.receipt.receipt_number,
            "issued_at": tx.receipt.issued_at.isoformat(),
        }
        if tx.receipt
        else None,
        "telemetry": [
            {
                "id": str(r.id),
                "delivered_litres": str(r.delivered_litres),
                "flow_rate_lpm": str(r.flow_rate_lpm),
                "pulse_count": r.pulse_count,
                "pump_status": r.pump_status,
                "sensor_status": r.sensor_status,
                "is_anomaly": r.is_anomaly,
                "is_simulated": r.is_simulated,
                "source": r.source,
                "recorded_at": r.recorded_at.isoformat(),
            }
            for r in (tx.telemetry_rows or [])
        ],
        "faults": [
            {
                "id": str(f.id),
                "fault_code": f.fault_code,
                "severity": f.severity,
                "message": f.message,
                "safe_shutdown_triggered": f.safe_shutdown_triggered,
                "is_resolved": f.is_resolved,
                "created_at": f.created_at.isoformat(),
            }
            for f in (tx.faults or [])
        ],
        "created_at": tx.created_at.isoformat(),
        "paid_at": tx.paid_at.isoformat() if tx.paid_at else None,
        "started_at": tx.started_at.isoformat() if tx.started_at else None,
        "completed_at": tx.completed_at.isoformat() if tx.completed_at else None,
    }


# ---------------------------------------------------------------------------
# MODULE 01: SMART QR ACCESS & MACHINES
# ---------------------------------------------------------------------------
@router.get("/machines")
def list_machines(db: Session = Depends(get_db)):
    machines = db.query(Machine).options(joinedload(Machine.device)).order_by(Machine.machine_code.asc()).all()
    return [_machine_dict(m) for m in machines]


@router.get("/machines/{machine_code}")
def get_machine(machine_code: str, db: Session = Depends(get_db)):
    m = (
        db.query(Machine)
        .options(joinedload(Machine.device))
        .filter(Machine.machine_code == machine_code.upper())
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail=f"Machine '{machine_code}' not found.")
    return _machine_dict(m)


@router.get("/qr/verify/{qr_token}")
def verify_qr_access(qr_token: str, db: Session = Depends(get_db)):
    token = qr_token.strip()
    m = (
        db.query(Machine)
        .options(joinedload(Machine.device))
        .filter((Machine.qr_token == token) | (Machine.machine_code == token.upper()))
        .first()
    )
    if not m:
        raise HTTPException(status_code=404, detail="Invalid QR code. No ProofVend machine matches this token.")
    if not m.is_enabled:
        return {
            "accessible": False,
            "reason": "MACHINE_DISABLED",
            "message": f"Machine {m.machine_code} is currently disabled by operator.",
            "machine": _machine_dict(m),
        }
    if m.status in {"FAULT_LOCKED", "MAINTENANCE", "DISABLED", "OFFLINE", "DISPENSING"}:
        messages = {
            "OFFLINE": f"Machine {m.machine_code} is currently OFFLINE (device not connected). Please try another unit.",
            "DISPENSING": f"Machine {m.machine_code} is already active with another delivery. Please wait until it finishes.",
            "FAULT_LOCKED": f"Machine {m.machine_code} is locked due to an active safety fault.",
            "MAINTENANCE": f"Machine {m.machine_code} is undergoing maintenance.",
            "DISABLED": f"Machine {m.machine_code} is disabled by operator.",
        }
        return {
            "accessible": False,
            "reason": m.status,
            "message": messages.get(m.status, f"Machine {m.machine_code} is unavailable ({m.status})."),
            "machine": _machine_dict(m),
        }
    return {
        "accessible": True,
        "reason": "READY",
        "message": f"Machine {m.machine_code} verified and ready for purchase.",
        "machine": _machine_dict(m),
    }


@router.get("/machines/{machine_code}/qr.png")
def get_machine_qr_png(machine_code: str, db: Session = Depends(get_db)):
    settings = get_settings()
    m = db.query(Machine).filter(Machine.machine_code == machine_code.upper()).first()
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")
    target_url = f"{settings.public_web_url.rstrip('/')}/machines/{m.machine_code}?qr={m.qr_token}"
    img = qrcode.make(target_url)
    buf = BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


class MachineToggleIn(BaseModel):
    is_enabled: bool | None = None
    status: str | None = None
    operating_mode: str | None = None
    pulses_per_litre: int | None = Field(default=None, ge=50, le=5000)
    calibration_factor: Decimal | None = Field(default=None, gt=0, le=5)


@router.patch("/machines/{machine_code}")
def update_machine(
    machine_code: str,
    payload: MachineToggleIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    m = db.query(Machine).options(joinedload(Machine.device)).filter(Machine.machine_code == machine_code.upper()).first()
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")

    if payload.is_enabled is not None:
        m.is_enabled = payload.is_enabled
        if not payload.is_enabled:
            m.status = "DISABLED"
    if payload.status in {"AVAILABLE", "OFFLINE", "MAINTENANCE", "DISABLED", "FAULT_LOCKED"}:
        m.status = payload.status
    if payload.operating_mode in {"SIMULATION", "HARDWARE"}:
        m.operating_mode = payload.operating_mode
        if m.device:
            m.device.is_simulated = payload.operating_mode == "SIMULATION"
    if payload.pulses_per_litre is not None:
        m.pulses_per_litre = payload.pulses_per_litre
    if payload.calibration_factor is not None:
        m.calibration_factor = payload.calibration_factor

    _audit(db, principal.email, principal.role, "MACHINE_UPDATED", "MACHINE", m.machine_code, payload.model_dump(exclude_none=True, mode="json"))
    db.commit()
    db.refresh(m)
    return _machine_dict(m)


# ---------------------------------------------------------------------------
# MODULE 02: DIGITAL PAYMENT ENGINE (RAZORPAY TEST MODE)
# ---------------------------------------------------------------------------
class CreateOrderIn(BaseModel):
    machine_code: str
    requested_litres: Decimal = Field(gt=0, le=100)
    customer_email: str | None = "customer@demo.proofvend.local"


@router.post("/payments/order", status_code=201)
async def create_payment_order(payload: CreateOrderIn, db: Session = Depends(get_db)):
    m = db.query(Machine).options(joinedload(Machine.device)).filter(Machine.machine_code == payload.machine_code.upper()).first()
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")
    if not m.is_enabled or m.status in {"DISABLED", "FAULT_LOCKED", "MAINTENANCE"}:
        raise HTTPException(status_code=409, detail=f"Machine {m.machine_code} is unavailable ({m.status}).")

    try:
        estimated = calculate_estimated_amount(payload.requested_litres, m.price_per_litre)
    except BillingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    user = None
    if payload.customer_email:
        user = db.query(V2User).filter(V2User.email == payload.customer_email.lower()).first()

    tx = V2Transaction(
        reference_code=f"PV2-{uuid.uuid4().hex[:8].upper()}",
        user_id=user.id if user else None,
        machine_id=m.id,
        device_id=m.device.id if m.device else None,
        status="PAYMENT_PENDING",
        mode=m.operating_mode,
        is_simulated=m.operating_mode == "SIMULATION",
        requested_litres=round_litres(payload.requested_litres),
        price_per_litre=m.price_per_litre,
        estimated_amount=estimated,
    )
    db.add(tx)
    db.flush()

    order = create_razorpay_order(estimated, receipt=tx.reference_code, notes={"tx_id": str(tx.id), "machine": m.machine_code})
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
    db.add(payment)
    _audit(db, payload.customer_email or "guest", "CUSTOMER", "PAYMENT_ORDER_CREATED", "TRANSACTION", tx.id, {"order_id": order.order_id, "provider": order.provider})
    db.commit()

    return {
        "transaction_id": str(tx.id),
        "reference_code": tx.reference_code,
        "order_id": order.order_id,
        "amount": str(order.amount),
        "amount_paise": order.amount_paise,
        "currency": order.currency,
        "provider": order.provider,
        "is_demo": order.is_demo,
        "razorpay_key_id": order.key_id_public,
        "note": order.note,
    }


class VerifyPaymentIn(BaseModel):
    transaction_id: str
    razorpay_order_id: str
    razorpay_payment_id: str | None = None
    razorpay_signature: str | None = None
    confirm_demo_fallback: bool = False


@router.post("/payments/verify")
async def verify_payment(payload: VerifyPaymentIn, db: Session = Depends(get_db)):
    try:
        tx_uuid = uuid.UUID(payload.transaction_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid transaction UUID.") from exc

    tx = db.query(V2Transaction).options(joinedload(V2Transaction.payment), joinedload(V2Transaction.machine)).filter(V2Transaction.id == tx_uuid).first()
    if not tx or not tx.payment:
        raise HTTPException(status_code=404, detail="Transaction or payment order not found.")

    # Duplicate payment prevention
    if tx.status in {"PAID", "DISPENSING", "COMPLETED"}:
        raise HTTPException(status_code=409, detail="Payment already verified for this transaction.")
    if tx.payment.gateway_order_id != payload.razorpay_order_id:
        raise HTTPException(status_code=400, detail="Order ID mismatch.")

    settings = get_settings()
    if settings.razorpay_configured and not tx.payment.is_demo:
        if not payload.razorpay_payment_id or not payload.razorpay_signature:
            raise HTTPException(status_code=400, detail="Missing Razorpay payment ID or signature.")
        if not verify_payment_signature(payload.razorpay_order_id, payload.razorpay_payment_id, payload.razorpay_signature):
            tx.payment.status = "FAILED"
            tx.payment.failure_reason = "Invalid HMAC-SHA256 payment signature."
            tx.status = "FAILED"
            db.commit()
            raise HTTPException(status_code=400, detail="Payment signature verification failed.")
        tx.payment.gateway_payment_id = payload.razorpay_payment_id
        tx.payment.signature_verified = True
        tx.payment.status = "CAPTURED"
    else:
        if not payload.confirm_demo_fallback:
            raise HTTPException(
                status_code=400,
                detail="Razorpay Test Mode keys are not configured; set confirm_demo_fallback=true to run DEMO_TEST_FALLBACK.",
            )
        tx.payment.gateway_payment_id = f"pay_demo_{uuid.uuid4().hex[:12]}"
        tx.payment.signature_verified = False
        tx.payment.status = "DEMO_TEST_CAPTURED"
        tx.payment.is_demo = True

    tx.amount_paid = tx.payment.amount
    tx.status = "PAID"
    tx.paid_at = _utcnow()
    _audit(db, "PAYMENT_VERIFIER", "SYSTEM", "PAYMENT_VERIFIED", "TRANSACTION", tx.id, {"status": tx.payment.status, "is_demo": tx.payment.is_demo})
    db.commit()

    await ws_manager.broadcast("v2_transaction", {"transaction_id": str(tx.id), "status": tx.status})
    return _tx_dict(tx)


@router.post("/payments/webhook/razorpay")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None, alias="X-Razorpay-Signature"),
    db: Session = Depends(get_db),
):
    raw = await request.body()
    if not verify_webhook_signature(raw, x_razorpay_signature):
        raise HTTPException(status_code=401, detail="Invalid or unconfigured X-Razorpay-Signature webhook.")
    event = json.loads(raw.decode("utf-8"))
    event_type = event.get("event")
    if event_type == "payment.captured":
        ent = event.get("payload", {}).get("payment", {}).get("entity", {})
        order_id = ent.get("order_id")
        payment_id = ent.get("id")
        pay = db.query(V2Payment).filter(V2Payment.gateway_order_id == order_id).first()
        if pay:
            pay.webhook_verified = True
            pay.gateway_payment_id = payment_id
            pay.status = "CAPTURED"
            tx = db.get(V2Transaction, pay.transaction_id)
            if tx and tx.status == "PAYMENT_PENDING":
                tx.status = "PAID"
                tx.amount_paid = pay.amount
                tx.paid_at = _utcnow()
            db.commit()
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# MODULE 03: IoT DEVICE CONTROLLER (REGISTRATION, HEARTBEAT, COMMANDS, ACK)
# ---------------------------------------------------------------------------
class RegisterDeviceIn(BaseModel):
    machine_code: str
    device_uid: str
    hardware_model: str = "ESP32-WROOM-32"
    firmware_version: str = "v2.0.0-mqtt"
    device_api_key: str = Field(min_length=8)


@router.post("/devices/register", status_code=201)
def register_device(
    payload: RegisterDeviceIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    m = db.query(Machine).filter(Machine.machine_code == payload.machine_code.upper()).first()
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")
    existing = db.query(V2Device).filter(V2Device.device_uid == payload.device_uid).first()
    if existing:
        raise HTTPException(status_code=409, detail="Device UID already registered.")
    dev = V2Device(
        machine_id=m.id,
        device_uid=payload.device_uid,
        hardware_model=payload.hardware_model,
        firmware_version=payload.firmware_version,
        mqtt_client_id=f"pv-{payload.device_uid.lower()}",
        api_key_hash=hash_api_key(payload.device_api_key),
        is_simulated=m.operating_mode == "SIMULATION",
    )
    db.add(dev)
    _audit(db, principal.email, principal.role, "DEVICE_REGISTERED", "DEVICE", payload.device_uid)
    db.commit()
    return {"id": str(dev.id), "device_uid": dev.device_uid, "machine_code": m.machine_code}


class HeartbeatIn(BaseModel):
    rssi_dbm: int | None = None
    firmware_version: str | None = None
    pump_status: str = "IDLE"
    sensor_status: str = "CONNECTED"


@router.post("/devices/{device_uid}/heartbeat")
async def device_heartbeat(
    device_uid: str,
    payload: HeartbeatIn,
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    dev = db.query(V2Device).filter(V2Device.device_uid == device_uid).first()
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found.")
    if not verify_api_key(api_key, dev.api_key_hash):
        raise HTTPException(status_code=403, detail="Invalid device API key.")

    dev.last_heartbeat_at = _utcnow()
    dev.connection_status = "ONLINE"
    dev.rssi_dbm = payload.rssi_dbm
    dev.pump_status = payload.pump_status
    dev.sensor_status = payload.sensor_status
    if payload.firmware_version:
        dev.firmware_version = payload.firmware_version
    if not dev.is_simulated:
        dev.hardware_verified = True
        m = db.get(Machine, dev.machine_id)
        if m and m.status == "OFFLINE":
            m.status = "AVAILABLE"
    db.commit()

    await ws_manager.broadcast("v2_device", {"device_uid": dev.device_uid, "connection_status": "ONLINE"})
    return {"status": "ok", "timestamp": dev.last_heartbeat_at.isoformat()}


class IssueCommandIn(BaseModel):
    command_type: str  # START_PUMP | STOP_PUMP | EMERGENCY_SHUTDOWN | RESET_FAULT | PING
    payload: dict | None = None


@router.post("/machines/{machine_code}/commands", status_code=201)
async def issue_machine_command(
    machine_code: str,
    body: IssueCommandIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    allowed = {"START_PUMP", "STOP_PUMP", "EMERGENCY_SHUTDOWN", "RESET_FAULT", "PING", "CALIBRATE"}
    ctype = body.command_type.upper()
    if ctype not in allowed:
        raise HTTPException(status_code=400, detail=f"Invalid command_type. Allowed: {sorted(allowed)}")

    m = db.query(Machine).options(joinedload(Machine.device)).filter(Machine.machine_code == machine_code.upper()).first()
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")

    cmd = MachineCommand(
        machine_id=m.id,
        device_id=m.device.id if m.device else None,
        command_type=ctype,
        payload=body.payload,
        status="PENDING",
        issued_by=principal.email,
    )
    db.add(cmd)
    db.flush()

    if ctype == "EMERGENCY_SHUTDOWN":
        m.status = "FAULT_LOCKED"
        if m.device:
            m.device.pump_status = "SAFE_SHUTDOWN"
    elif ctype == "RESET_FAULT" and m.status == "FAULT_LOCKED":
        m.status = "AVAILABLE" if m.is_enabled else "DISABLED"
        if m.device:
            m.device.pump_status = "IDLE"

    if m.device:
        published = mqtt_service.publish_command(
            m.device.device_uid,
            {"command_id": str(cmd.id), "command_type": ctype, "payload": body.payload or {}},
        )
        if published:
            cmd.status = "PUBLISHED"
            cmd.published_at = _utcnow()

    _audit(db, principal.email, principal.role, f"COMMAND_{ctype}", "MACHINE", m.machine_code, {"command_id": str(cmd.id)})
    db.commit()
    return {
        "id": str(cmd.id),
        "command_type": cmd.command_type,
        "status": cmd.status,
        "mqtt_published": cmd.status == "PUBLISHED",
    }


@router.post("/commands/{command_id}/ack")
def ack_command(
    command_id: str,
    ack_message: str = Query(default="ACKNOWLEDGED"),
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    cmd = db.get(MachineCommand, uuid.UUID(command_id))
    if not cmd:
        raise HTTPException(status_code=404, detail="Command not found.")
    dev = db.get(V2Device, cmd.device_id) if cmd.device_id else None
    if not dev or not verify_api_key(api_key, dev.api_key_hash):
        raise HTTPException(status_code=403, detail="Unauthorized device ACK.")
    cmd.status = "ACKNOWLEDGED"
    cmd.ack_message = ack_message
    cmd.acknowledged_at = _utcnow()
    db.commit()
    return {"status": "acknowledged", "command_id": str(cmd.id)}


# ---------------------------------------------------------------------------
# MODULE 04, 05, 06: TELEMETRY, VERIFICATION, FAULTS, REFUND, RECEIPT
# ---------------------------------------------------------------------------
class V2TelemetryIn(BaseModel):
    transaction_id: str | None = None
    pulse_count: int = Field(ge=0)
    flow_rate_lpm: Decimal = Field(ge=0, le=50)
    delivered_litres: Decimal | None = Field(default=None, ge=0, le=1000)
    pump_status: str = "RUNNING"
    sensor_status: str = "OK"
    tank_level_litres: Decimal | None = Field(default=None, ge=0, le=10000)


@router.post("/devices/{device_uid}/telemetry", status_code=201)
async def ingest_v2_telemetry(
    device_uid: str,
    payload: V2TelemetryIn,
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    dev = db.query(V2Device).filter(V2Device.device_uid == device_uid).first()
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found.")
    if not verify_api_key(api_key, dev.api_key_hash):
        raise HTTPException(status_code=403, detail="Invalid device API key.")

    m = db.get(Machine, dev.machine_id)
    if not m:
        raise HTTPException(status_code=404, detail="Machine not found.")

    tx = None
    if payload.transaction_id:
        tx = db.get(V2Transaction, uuid.UUID(payload.transaction_id))
        if not tx:
            raise HTTPException(status_code=404, detail="Transaction not found.")

    # Calculate calibrated volume strictly from pulses if delivered_litres omitted
    calc_litres = (
        round_litres(payload.delivered_litres)
        if payload.delivered_litres is not None
        else round_litres((Decimal(payload.pulse_count) / Decimal(max(1, m.pulses_per_litre))) * m.calibration_factor)
    )

    is_sim = m.operating_mode == "SIMULATION"
    row = SensorTelemetry(
        machine_id=m.id,
        device_id=dev.id,
        transaction_id=tx.id if tx else None,
        delivered_litres=calc_litres,
        flow_rate_lpm=round_litres(payload.flow_rate_lpm),
        pulse_count=payload.pulse_count,
        pump_status=payload.pump_status.upper(),
        sensor_status=payload.sensor_status.upper(),
        is_simulated=is_sim,
        source="SIMULATION_API" if is_sim else "ESP32_HARDWARE",
    )
    db.add(row)

    dev.current_flow_rate = round_litres(payload.flow_rate_lpm)
    dev.last_pulse_count = payload.pulse_count
    dev.pump_status = payload.pump_status.upper()
    dev.sensor_status = payload.sensor_status.upper()
    dev.connection_status = "ONLINE"
    dev.last_heartbeat_at = _utcnow()
    if not is_sim:
        dev.hardware_verified = True
    if payload.tank_level_litres is not None:
        m.tank_level_litres = round_money(payload.tank_level_litres)

    faults = evaluate_telemetry_faults(
        db=db,
        machine=m,
        device=dev,
        tx=tx,
        flow_rate_lpm=round_litres(payload.flow_rate_lpm),
        pump_status=payload.pump_status,
        sensor_status=payload.sensor_status,
        tank_level_litres=payload.tank_level_litres,
        is_simulated=is_sim,
    )
    if faults:
        row.is_anomaly = True

    if tx and tx.status == "DISPENSING" and payload.sensor_status.upper() in {"OK", "CONNECTED"}:
        tx.delivered_litres = max(tx.delivered_litres, calc_litres)
        tx.final_pulse_count = max(tx.final_pulse_count, payload.pulse_count)
        tx.valid_telemetry_count += 1
        tx.sensor_verified = True

    db.commit()
    await ws_manager.broadcast(
        "v2_telemetry",
        {
            "machine_code": m.machine_code,
            "transaction_id": str(tx.id) if tx else None,
            "delivered_litres": str(calc_litres),
            "flow_rate_lpm": str(row.flow_rate_lpm),
            "pulse_count": row.pulse_count,
            "pump_status": row.pump_status,
            "sensor_status": row.sensor_status,
            "is_simulated": is_sim,
            "faults_triggered": len(faults),
        },
    )
    return {"id": str(row.id), "delivered_litres": str(calc_litres), "faults_triggered": [f.fault_code for f in faults]}


class SimRunIn(BaseModel):
    delivery_ratio: Decimal = Field(default=Decimal("0.82"), ge=0, le=1)
    inject_fault: str | None = None  # FLOW_SENSOR_DISCONNECTED | PUMP_FAILURE | EMPTY_TANK | ABNORMAL_FLOW


@router.post("/transactions/{transaction_id}/simulate-dispense")
async def simulate_v2_dispense(
    transaction_id: str,
    body: SimRunIn,
    db: Session = Depends(get_db),
):
    """Explicitly SIMULATION-MODE ONLY controlled test dispense + optional fault injection."""
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine).joinedload(Machine.device))
        .filter(V2Transaction.id == uuid.UUID(transaction_id))
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if tx.mode != "SIMULATION":
        raise HTTPException(status_code=403, detail="Simulation endpoint is strictly disabled for HARDWARE mode machines.")
    if tx.status not in {"PAID", "DISPENSING"}:
        raise HTTPException(status_code=409, detail=f"Transaction must be PAID before dispensing (current: {tx.status}).")

    m = tx.machine
    dev = m.device
    tx.status = "DISPENSING"
    tx.started_at = tx.started_at or _utcnow()

    target = round_litres(tx.requested_litres * body.delivery_ratio)
    pulses_per_litre = max(1, m.pulses_per_litre)

    steps = 5
    for idx in range(1, steps + 1):
        frac = Decimal(idx) / Decimal(steps)
        vol = round_litres(target * frac)
        pulses = int((vol * Decimal(pulses_per_litre)).to_integral_value())
        is_last = idx == steps
        flow = Decimal("5.400") if not is_last else Decimal("0.000")
        pump = "RUNNING" if not is_last else "IDLE"
        sensor = "OK"

        if is_last and body.inject_fault == "FLOW_SENSOR_DISCONNECTED":
            sensor = "DISCONNECTED"
        elif is_last and body.inject_fault == "PUMP_FAILURE":
            pump = "FAULT"
            flow = Decimal("0.000")
        elif is_last and body.inject_fault == "ABNORMAL_FLOW":
            flow = Decimal("22.500")

        tel = SensorTelemetry(
            machine_id=m.id,
            device_id=dev.id if dev else None,
            transaction_id=tx.id,
            delivered_litres=vol,
            flow_rate_lpm=flow,
            pulse_count=pulses,
            pump_status=pump,
            sensor_status=sensor,
            is_anomaly=bool(is_last and body.inject_fault),
            is_simulated=True,
            source="CONTROLLED_SIMULATOR",
        )
        db.add(tel)

    tx.delivered_litres = target
    tx.final_pulse_count = int((target * Decimal(pulses_per_litre)).to_integral_value())
    tx.valid_telemetry_count = steps if not body.inject_fault else max(1, steps - 1)
    tx.sensor_verified = True
    tx.avg_flow_rate = Decimal("5.400") if target > 0 else Decimal("0.000")

    faults = []
    if body.inject_fault:
        tank = Decimal("2.00") if body.inject_fault == "EMPTY_TANK" else m.tank_level_litres
        faults = evaluate_telemetry_faults(
            db=db,
            machine=m,
            device=dev,
            tx=tx,
            flow_rate_lpm=Decimal("22.500") if body.inject_fault == "ABNORMAL_FLOW" else Decimal("0.000"),
            pump_status="FAULT" if body.inject_fault == "PUMP_FAILURE" else "RUNNING",
            sensor_status="DISCONNECTED" if body.inject_fault == "FLOW_SENSOR_DISCONNECTED" else "OK",
            tank_level_litres=tank,
            is_simulated=True,
        )

    # Finalize server-side billing strictly with Decimal math
    bill = calculate_final_billing(tx.delivered_litres, tx.price_per_litre, tx.amount_paid)
    tx.actual_charge = bill.actual_charge
    tx.refund_due = bill.refund_due
    tx.status = "FAULT_STOPPED" if faults and any(f.safe_shutdown_triggered for f in faults) else "COMPLETED"
    tx.completed_at = _utcnow()
    tx.completion_reason = (
        f"[SIMULATION] Fault triggered: {body.inject_fault}"
        if body.inject_fault
        else f"[SIMULATION] Delivered {tx.delivered_litres}L of {tx.requested_litres}L."
    )

    if bill.refund_due > ZERO_MONEY:
        pay = db.query(V2Payment).filter(V2Payment.transaction_id == tx.id).first()
        db.add(
            V2Refund(
                transaction_id=tx.id,
                payment_id=pay.id if pay else None,
                idempotency_key=f"idem-ref-{tx.id}",
                refund_type="FULL" if bill.delivered_litres == 0 else "PARTIAL",
                amount_due=bill.refund_due,
                amount_processed=ZERO_MONEY,
                status="DUE",
                reason=tx.completion_reason,
                is_demo=True,
            )
        )

    db.flush()
    ensure_receipt(db, tx, customer_email="customer@demo.proofvend.local")
    _audit(db, "CONTROLLED_SIMULATOR", "SYSTEM", "TX_SIMULATED_COMPLETE", "TRANSACTION", tx.id, {"refund_due": str(tx.refund_due)})
    db.commit()

    tx = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
            joinedload(V2Transaction.receipt),
            joinedload(V2Transaction.telemetry_rows),
            joinedload(V2Transaction.faults),
        )
        .filter(V2Transaction.id == tx.id)
        .first()
    )
    await ws_manager.broadcast("v2_transaction", {"transaction_id": str(tx.id), "status": tx.status})
    return _tx_dict(tx)


@router.get("/transactions")
def list_v2_transactions(db: Session = Depends(get_db)):
    rows = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
            joinedload(V2Transaction.receipt),
            joinedload(V2Transaction.telemetry_rows),
            joinedload(V2Transaction.faults),
        )
        .order_by(V2Transaction.created_at.desc())
        .all()
    )
    return [_tx_dict(t) for t in rows]


@router.get("/transactions/{transaction_id}")
def get_v2_transaction(transaction_id: str, db: Session = Depends(get_db)):
    tx = (
        db.query(V2Transaction)
        .options(
            joinedload(V2Transaction.machine),
            joinedload(V2Transaction.payment),
            joinedload(V2Transaction.refund),
            joinedload(V2Transaction.receipt),
            joinedload(V2Transaction.telemetry_rows),
            joinedload(V2Transaction.faults),
        )
        .filter(V2Transaction.id == uuid.UUID(transaction_id))
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    return _tx_dict(tx)


@router.get("/receipts/{transaction_id}")
def get_receipt_json(transaction_id: str, db: Session = Depends(get_db)):
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine), joinedload(V2Transaction.refund), joinedload(V2Transaction.receipt))
        .filter(V2Transaction.id == uuid.UUID(transaction_id))
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    receipt = tx.receipt or ensure_receipt(db, tx)
    db.commit()
    return {
        "id": str(receipt.id),
        "receipt_number": receipt.receipt_number,
        "transaction_id": str(tx.id),
        "reference_code": tx.reference_code,
        "machine_code": receipt.machine_code,
        "requested_litres": str(receipt.requested_litres),
        "delivered_litres": str(receipt.delivered_litres),
        "amount_paid": str(receipt.amount_paid),
        "actual_charge": str(receipt.actual_charge),
        "refund_amount": str(receipt.refund_amount),
        "refund_processed": str(tx.refund_processed),
        "refund_status": receipt.refund_status,
        "sensor_verified": receipt.sensor_verified,
        "sensor_source": receipt.sensor_source,
        "fault_summary": receipt.fault_summary,
        "issued_at": receipt.issued_at.isoformat(),
        "is_simulated": tx.is_simulated,
    }


@router.get("/receipts/{transaction_id}/pdf")
def download_receipt_pdf(transaction_id: str, db: Session = Depends(get_db)):
    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine), joinedload(V2Transaction.refund), joinedload(V2Transaction.receipt))
        .filter(V2Transaction.id == uuid.UUID(transaction_id))
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    receipt = tx.receipt or ensure_receipt(db, tx)
    db.commit()
    pdf_bytes = build_receipt_pdf(receipt, tx)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{receipt.receipt_number}.pdf"'},
    )


@router.get("/refunds")
def list_v2_refunds(db: Session = Depends(get_db)):
    rows = db.query(V2Refund).order_by(V2Refund.created_at.desc()).all()
    return [
        {
            "id": str(r.id),
            "transaction_id": str(r.transaction_id),
            "refund_type": r.refund_type,
            "amount_due": str(r.amount_due),
            "amount_processed": str(r.amount_processed),
            "status": r.status,
            "gateway_refund_id": r.gateway_refund_id,
            "reason": r.reason,
            "is_demo": r.is_demo,
            "created_at": r.created_at.isoformat(),
            "processed_at": r.processed_at.isoformat() if r.processed_at else None,
        }
        for r in rows
    ]


@router.post("/refunds/{refund_id}/process")
async def process_v2_refund(
    refund_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    ref = db.get(V2Refund, uuid.UUID(refund_id))
    if not ref:
        raise HTTPException(status_code=404, detail="Refund record not found.")
    # Idempotency guard
    if ref.status in {"PROCESSED", "DEMO_PROCESSED"}:
        return {
            "id": str(ref.id),
            "status": ref.status,
            "amount_processed": str(ref.amount_processed),
            "idempotent_replay": True,
        }

    pay = db.get(V2Payment, ref.payment_id) if ref.payment_id else None
    result = issue_razorpay_refund(
        payment_id=pay.gateway_payment_id if pay else "",
        amount_inr=ref.amount_due,
        idempotency_key=ref.idempotency_key,
        reason=ref.reason,
    )
    ref.gateway_refund_id = result.refund_id
    ref.amount_processed = result.amount
    ref.status = result.status
    ref.is_demo = result.is_demo
    ref.processed_at = _utcnow()

    tx = db.get(V2Transaction, ref.transaction_id)
    if tx:
        tx.refund_processed = result.amount
        rcp = db.query(Receipt).filter(Receipt.transaction_id == tx.id).first()
        if rcp:
            rcp.refund_status = result.status

    _audit(db, principal.email, principal.role, "REFUND_PROCESSED", "REFUND", ref.id, {"status": ref.status, "amount": str(ref.amount_processed)})
    db.commit()
    return {
        "id": str(ref.id),
        "status": ref.status,
        "amount_processed": str(ref.amount_processed),
        "gateway_refund_id": ref.gateway_refund_id,
        "is_demo": ref.is_demo,
        "note": result.note,
    }


@router.get("/faults")
def list_faults(db: Session = Depends(get_db)):
    rows = db.query(FaultEvent).order_by(FaultEvent.is_resolved.asc(), FaultEvent.created_at.desc()).all()
    return [
        {
            "id": str(f.id),
            "machine_id": str(f.machine_id),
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
        for f in rows
    ]


@router.post("/faults/{fault_id}/resolve")
def resolve_fault(
    fault_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    f = db.get(FaultEvent, uuid.UUID(fault_id))
    if not f:
        raise HTTPException(status_code=404, detail="Fault event not found.")
    f.is_resolved = True
    f.resolved_at = _utcnow()
    f.resolved_by = principal.email
    _audit(db, principal.email, principal.role, "FAULT_RESOLVED", "FAULT", f.id, {"fault_code": f.fault_code})
    db.commit()
    return {"id": str(f.id), "is_resolved": True}


# ---------------------------------------------------------------------------
# MODULE 08: OPERATOR OVERVIEW & AUDIT LOGS
# ---------------------------------------------------------------------------
@router.get("/operator/overview")
def operator_overview(
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator),
):
    settings = get_settings()
    machines = db.query(Machine).options(joinedload(Machine.device)).all()
    txs = db.query(V2Transaction).all()
    faults = db.query(FaultEvent).all()
    refunds = db.query(V2Refund).all()
    audits = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(25).all()

    total_water = round_litres(sum((t.delivered_litres for t in txs), ZERO_LITRE))
    total_revenue = round_money(sum((t.actual_charge for t in txs), ZERO_MONEY))
    total_refund_due = round_money(sum((max(ZERO_MONEY, r.amount_due - r.amount_processed) for r in refunds), ZERO_MONEY))
    total_refund_proc = round_money(sum((r.amount_processed for r in refunds), ZERO_MONEY))

    return {
        "auth": {
            "actor": principal.email,
            "role": principal.role,
            "source": principal.auth_source,
            "supabase_configured": settings.supabase_auth_configured,
        },
        "integrations": {
            "razorpay_test_mode": settings.razorpay_configured,
            "mqtt_enabled": settings.mqtt_enabled,
            "mqtt_connected": mqtt_service.connected,
            "database": "sqlite" if settings.is_sqlite else "postgresql",
        },
        "kpis": {
            "total_machines": len(machines),
            "active_machines": sum(1 for m in machines if m.status in {"AVAILABLE", "DISPENSING"}),
            "offline_machines": sum(1 for m in machines if m.status in {"OFFLINE", "DISABLED", "FAULT_LOCKED"}),
            "total_transactions": len(txs),
            "water_consumption_litres": str(total_water),
            "revenue_inr": str(total_revenue),
            "refund_due_inr": str(total_refund_due),
            "refund_processed_inr": str(total_refund_proc),
            "open_faults": sum(1 for f in faults if not f.is_resolved),
            "critical_faults": sum(1 for f in faults if not f.is_resolved and f.severity == "CRITICAL"),
        },
        "machines": [_machine_dict(m) for m in machines],
        "audit_logs": [
            {
                "id": str(a.id),
                "actor": a.actor,
                "role": a.actor_role,
                "action": a.action,
                "entity_type": a.entity_type,
                "entity_id": a.entity_id,
                "created_at": a.created_at.isoformat(),
            }
            for a in audits
        ],
    }
