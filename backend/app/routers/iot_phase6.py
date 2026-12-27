"""Phase 6 IoT Activation, Delivery Verification, Timeout Safety & Live Status APIs."""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session, joinedload

from ..billing import round_litres
from ..config import get_settings
from ..database import get_db
from ..models_v2 import (
    AuditLog,
    FaultEvent,
    Machine,
    MachineCommand,
    V2Device,
    V2Transaction,
)
from ..security import extract_device_key, verify_api_key
from ..services.delivery_verification import (
    DeliveryVerificationError,
    verify_and_record_telemetry,
)
from ..services.fault_engine import trigger_safe_shutdown
from ..services.mqtt_service import mqtt_service, topic_map
from ..services.supabase_auth import AuthPrincipal, require_authenticated, require_operator, sync_local_user
from ..websocket import ws_manager

router = APIRouter(prefix="/api/iot", tags=["Phase 6 IoT & Verification"])


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


@router.get("/status")
def get_iot_status(
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Live MQTT broker status, topic map, devices, heartbeats & active dispensing progress."""
    settings = get_settings()
    machines = db.query(Machine).options(joinedload(Machine.device)).order_by(Machine.machine_code.asc()).all()
    active_txs = (
        db.query(V2Transaction)
        .filter(V2Transaction.status.in_(["PAID", "DISPENSING"]))
        .all()
    )
    active_by_machine = {t.machine_id: t for t in active_txs}

    nodes = []
    for m in machines:
        d = m.device
        tx = active_by_machine.get(m.id)
        progress = 0.0
        if tx and tx.requested_litres > 0:
            progress = round(min(100.0, float((tx.delivered_litres / tx.requested_litres) * Decimal("100"))), 1)
        nodes.append(
            {
                "machine_id": str(m.id),
                "machine_code": m.machine_code,
                "name": m.name,
                "operating_mode": m.operating_mode,
                "machine_status": m.status,
                "pulses_per_litre": m.pulses_per_litre,
                "calibration_factor": str(m.calibration_factor),
                "device_uid": d.device_uid if d else None,
                "connection_status": d.connection_status if d else "UNLINKED",
                "sensor_status": d.sensor_status if d else "DISCONNECTED",
                "pump_status": d.pump_status if d else "IDLE",
                "hardware_verified": d.hardware_verified if d else False,
                "current_flow_rate": str(d.current_flow_rate) if d else "0.000",
                "last_pulse_count": d.last_pulse_count if d else 0,
                "last_heartbeat_at": d.last_heartbeat_at.isoformat() if (d and d.last_heartbeat_at) else None,
                "is_simulated": m.operating_mode == "SIMULATION",
                "active_transaction": {
                    "id": str(tx.id),
                    "reference_code": tx.reference_code,
                    "status": tx.status,
                    "requested_litres": str(tx.requested_litres),
                    "delivered_litres": str(tx.delivered_litres),
                    "progress_pct": progress,
                    "started_at": tx.started_at.isoformat() if tx.started_at else None,
                }
                if tx
                else None,
            }
        )

    return {
        "mqtt": {
            "enabled": settings.mqtt_enabled,
            "connected": mqtt_service.connected,
            "broker_host": settings.mqtt_broker_host if settings.mqtt_enabled else None,
            "topic_prefix": settings.mqtt_topic_prefix,
            "topics": topic_map(settings.mqtt_topic_prefix),
            "last_error": mqtt_service.last_error,
        },
        "safety_config": {
            "heartbeat_timeout_seconds": settings.heartbeat_timeout_seconds,
            "telemetry_max_age_seconds": settings.telemetry_max_age_seconds,
            "max_dispense_duration_seconds": settings.max_dispense_duration_seconds,
        },
        "nodes": nodes,
    }


@router.post("/activate/{transaction_id}")
async def activate_machine_after_payment(
    transaction_id: str,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_authenticated),
):
    """Payment-authorized machine activation command (NEVER callable directly by unverified frontend).

    Verifies:
      1. Caller owns transaction (or is OPERATOR/ADMIN)
      2. Transaction status == PAID with verified payment
      3. Machine is enabled and not FAULT_LOCKED / MAINTENANCE / DISABLED / DISPENSING
      4. Device is registered and (in HARDWARE mode) ONLINE
    Queues MachineCommand(START_PUMP) and publishes to proofvend/devices/{device_uid}/commands.
    """
    try:
        tx_uuid = uuid.UUID(transaction_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid transaction UUID.") from exc

    tx = (
        db.query(V2Transaction)
        .options(joinedload(V2Transaction.machine).joinedload(Machine.device), joinedload(V2Transaction.payment))
        .filter(V2Transaction.id == tx_uuid)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")

    if principal.role not in {"OPERATOR", "ADMIN"}:
        local = sync_local_user(db, principal)
        if tx.user_id != local.id:
            raise HTTPException(status_code=403, detail="Forbidden: you do not own this transaction.")

    if tx.status != "PAID":
        raise HTTPException(
            status_code=409,
            detail=f"Machine activation requires a PAID transaction (current: {tx.status}).",
        )
    if not tx.payment or tx.payment.status not in {"CAPTURED", "DEMO_TEST_CAPTURED"}:
        raise HTTPException(status_code=403, detail="No verified payment found for this transaction.")

    machine = tx.machine
    dev = machine.device if machine else None
    if not machine or not dev:
        raise HTTPException(status_code=409, detail="Machine has no registered ESP32 device.")

    if not machine.is_enabled or machine.status in {"DISABLED", "FAULT_LOCKED", "MAINTENANCE", "DISPENSING"}:
        raise HTTPException(status_code=409, detail=f"Machine {machine.machine_code} is unavailable ({machine.status}).")

    # Hardware mode strict online & verified payment enforcement
    if machine.operating_mode == "HARDWARE":
        if not (tx.payment.signature_verified or tx.payment.webhook_verified):
            raise HTTPException(
                status_code=403,
                detail="HARDWARE mode activation requires a cryptographically verified payment (signature or webhook).",
            )
        if dev.connection_status != "ONLINE":
            raise HTTPException(
                status_code=409,
                detail=f"ESP32 device '{dev.device_uid}' is {dev.connection_status}. Cannot activate offline hardware.",
            )

    now = _utcnow()
    tx.status = "DISPENSING"
    tx.started_at = now
    machine.status = "DISPENSING"

    cmd = MachineCommand(
        machine_id=machine.id,
        device_id=dev.id,
        transaction_id=tx.id,
        command_type="START_PUMP",
        payload={
            "transaction_id": str(tx.id),
            "machine_code": machine.machine_code,
            "target_litres": str(tx.requested_litres),
            "pulses_per_litre": machine.pulses_per_litre,
            "max_duration_seconds": get_settings().max_dispense_duration_seconds,
            "issued_at": now.isoformat(),
        },
        status="PENDING",
        issued_by=principal.email,
    )
    db.add(cmd)
    db.flush()

    published = mqtt_service.publish_command(
        dev.device_uid,
        {
            "command_id": str(cmd.id),
            "command_type": "START_PUMP",
            **cmd.payload,
        },
    )
    if published:
        cmd.status = "PUBLISHED"
        cmd.published_at = _utcnow()

    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="IOT_ACTIVATION_ISSUED",
            entity_type="MACHINE_COMMAND",
            entity_id=str(cmd.id),
            details={
                "transaction_id": str(tx.id),
                "device_uid": dev.device_uid,
                "mqtt_published": published,
                "mode": machine.operating_mode,
            },
        )
    )
    db.commit()

    await ws_manager.broadcast(
        "iot_activation",
        {
            "command_id": str(cmd.id),
            "transaction_id": str(tx.id),
            "machine_code": machine.machine_code,
            "device_uid": dev.device_uid,
            "mqtt_published": published,
            "mode": machine.operating_mode,
        },
    )
    return {
        "command_id": str(cmd.id),
        "transaction_id": str(tx.id),
        "machine_code": machine.machine_code,
        "device_uid": dev.device_uid,
        "command_type": "START_PUMP",
        "command_status": cmd.status,
        "mqtt_published": published,
        "operating_mode": machine.operating_mode,
    }


@router.post("/transactions/{transaction_id}/check-timeout")
async def check_dispense_timeout(
    transaction_id: str,
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Enforce fail-safe pump shutdown if a dispensing transaction exceeds max duration."""
    tx = db.query(V2Transaction).options(joinedload(V2Transaction.machine).joinedload(Machine.device)).filter(V2Transaction.id == uuid.UUID(transaction_id)).first()
    if not tx:
        raise HTTPException(status_code=404, detail="Transaction not found.")
    if tx.status != "DISPENSING" or not tx.started_at:
        return {"timed_out": False, "status": tx.status}

    settings = get_settings()
    started = tx.started_at if tx.started_at.tzinfo else tx.started_at.replace(tzinfo=timezone.utc)
    elapsed = (_utcnow() - started).total_seconds()
    if elapsed <= settings.max_dispense_duration_seconds:
        return {"timed_out": False, "elapsed_seconds": int(elapsed), "limit_seconds": settings.max_dispense_duration_seconds}

    reason = f"Dispense timeout ({int(elapsed)}s > {settings.max_dispense_duration_seconds}s). Safe shutdown engaged."
    cmd = trigger_safe_shutdown(db, tx.machine, tx.machine.device, tx, reason=reason)
    tx.status = "FAULT_STOPPED"
    db.add(
        FaultEvent(
            machine_id=tx.machine_id,
            device_id=tx.device_id,
            transaction_id=tx.id,
            fault_code="PUMP_TIMEOUT",
            severity="CRITICAL",
            message=reason,
            safe_shutdown_triggered=True,
            is_simulated=tx.is_simulated,
        )
    )
    db.commit()
    if tx.machine.device:
        mqtt_service.publish_command(
            tx.machine.device.device_uid,
            {"command_id": str(cmd.id), "command_type": "EMERGENCY_SHUTDOWN", "reason": reason},
        )
    return {"timed_out": True, "command_id": str(cmd.id), "elapsed_seconds": int(elapsed)}


@router.post("/devices/{device_uid}/telemetry", status_code=status.HTTP_201_CREATED)
async def ingest_verified_telemetry_http(
    device_uid: str,
    payload: dict,
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    """HTTP fallback mirror of MQTT telemetry topic using identical strict verification."""
    try:
        res = verify_and_record_telemetry(
            db=db,
            device_uid=device_uid,
            api_key=api_key,
            payload=payload,
            transport_source="ESP32_HTTP",
        )
    except DeliveryVerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    await ws_manager.broadcast(
        "device_telemetry",
        {
            "device_uid": res.device_uid,
            "machine_code": res.machine_code,
            "transaction_id": res.transaction_id,
            "delivered_litres": str(res.calculated_litres),
            "flow_rate_lpm": str(res.flow_rate_lpm),
            "pulse_count": res.pulse_count,
            "pump_status": res.pump_status,
            "sensor_status": res.sensor_status,
            "is_simulated": res.is_simulated,
            "faults_triggered": res.faults_triggered,
            "auto_stop_reason": res.auto_stop_reason,
        },
    )
    return {
        "telemetry_id": res.telemetry_id,
        "delivered_litres": str(res.calculated_litres),
        "pulse_count": res.pulse_count,
        "is_simulated": res.is_simulated,
        "faults_triggered": res.faults_triggered,
        "auto_stop_command_id": res.auto_stop_command_id,
        "auto_stop_reason": res.auto_stop_reason,
    }


@router.post("/commands/{command_id}/ack")
def ack_iot_command(
    command_id: str,
    ack_message: str = Query(default="ACK_OK"),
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
    cmd.ack_message = ack_message[:240]
    cmd.acknowledged_at = _utcnow()
    db.commit()
    return {"command_id": str(cmd.id), "status": cmd.status, "ack_message": cmd.ack_message}


class SimStepIn(BaseModel):
    transaction_id: str | None = None
    pulse_count: int = Field(ge=0)
    flow_rate: Decimal = Field(default=Decimal("5.200"), ge=0, le=50)
    pump_status: str = "RUNNING"
    sensor_status: str = "OK"


@router.post("/devices/{device_uid}/simulate-step")
async def simulate_telemetry_step(
    device_uid: str,
    body: SimStepIn,
    db: Session = Depends(get_db),
    _op: AuthPrincipal = Depends(require_operator),
):
    """Explicitly SIMULATION-MODE ONLY developer test step (blocked on HARDWARE units)."""
    dev = db.query(V2Device).filter(V2Device.device_uid == device_uid).first()
    if not dev:
        raise HTTPException(status_code=404, detail="Device not found.")
    m = db.get(Machine, dev.machine_id)
    if not m or m.operating_mode != "SIMULATION":
        raise HTTPException(
            status_code=403,
            detail="Simulation step is strictly disabled for HARDWARE mode devices.",
        )

    settings = get_settings()
    try:
        res = verify_and_record_telemetry(
            db=db,
            device_uid=device_uid,
            api_key=settings.sim_device_api_key,
            payload={
                "transaction_id": body.transaction_id,
                "pulse_count": body.pulse_count,
                "flow_rate": str(body.flow_rate),
                "pump_status": body.pump_status,
                "sensor_status": body.sensor_status,
                "is_simulated": True,
                "message_id": f"sim-{uuid.uuid4().hex[:12]}",
            },
            transport_source="SIMULATION_MODE",
        )
    except DeliveryVerificationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

    await ws_manager.broadcast(
        "device_telemetry",
        {
            "device_uid": res.device_uid,
            "machine_code": res.machine_code,
            "transaction_id": res.transaction_id,
            "delivered_litres": str(res.calculated_litres),
            "flow_rate_lpm": str(res.flow_rate_lpm),
            "pulse_count": res.pulse_count,
            "pump_status": res.pump_status,
            "sensor_status": res.sensor_status,
            "is_simulated": True,
            "faults_triggered": res.faults_triggered,
        },
    )
    return {
        "mode": "SIMULATION_MODE",
        "is_simulated": True,
        "delivered_litres": str(res.calculated_litres),
        "pulse_count": res.pulse_count,
        "faults_triggered": res.faults_triggered,
        "auto_stop_reason": res.auto_stop_reason,
    }
