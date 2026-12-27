"""Canonical Phase 2 Device API routes (/api/devices)."""

from datetime import datetime, timezone
import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..billing import round_litres, round_money
from ..database import get_db
from ..models_v2 import AuditLog, Machine, SensorTelemetry, V2Device, V2Transaction
from ..routers.machines import find_machine
from ..schemas_v2 import (
    DeviceHeartbeatIn,
    DeviceRegisterIn,
    DeviceSummaryOut,
    DeviceTelemetryIn,
)
from ..security import extract_device_key, hash_api_key, verify_api_key
from ..services.fault_engine import evaluate_telemetry_faults
from ..services.supabase_auth import AuthPrincipal, require_operator_strict
from ..websocket import ws_manager

router = APIRouter(prefix="/api/devices", tags=["Devices"])


def _find_device(db: Session, identifier: str) -> V2Device | None:
    try:
        uid = uuid.UUID(identifier)
        found = db.get(V2Device, uid)
        if found:
            return found
    except ValueError:
        pass
    return db.query(V2Device).filter(V2Device.device_uid == identifier.strip()).first()


@router.get("", response_model=list[DeviceSummaryOut])
def list_devices(db: Session = Depends(get_db)):
    return db.query(V2Device).order_by(V2Device.device_uid.asc()).all()


@router.get("/{device_id}", response_model=DeviceSummaryOut)
def get_device(device_id: str, db: Session = Depends(get_db)):
    dev = _find_device(db, device_id)
    if not dev:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found.")
    return dev


@router.post("/register", response_model=DeviceSummaryOut, status_code=status.HTTP_201_CREATED)
def register_device(
    payload: DeviceRegisterIn,
    db: Session = Depends(get_db),
    principal: AuthPrincipal = Depends(require_operator_strict),
):
    machine = find_machine(db, payload.machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail=f"Machine '{payload.machine_id}' not found.")
    if db.query(V2Device).filter(V2Device.machine_id == machine.id).first():
        raise HTTPException(status_code=409, detail=f"Machine '{machine.machine_code}' already has a linked device.")
    if db.query(V2Device).filter(V2Device.device_uid == payload.device_uid).first():
        raise HTTPException(status_code=409, detail=f"Device UID '{payload.device_uid}' already registered.")

    dev = V2Device(
        machine_id=machine.id,
        device_uid=payload.device_uid.strip(),
        hardware_model=payload.hardware_model.strip(),
        firmware_version=payload.firmware_version.strip(),
        mqtt_client_id=payload.mqtt_client_id or f"pv-{payload.device_uid.lower()}",
        connection_status="OFFLINE",
        sensor_status="DISCONNECTED",
        pump_status="IDLE",
        hardware_verified=False,
        api_key_hash=hash_api_key(payload.device_api_key),
        is_simulated=machine.operating_mode == "SIMULATION",
    )
    db.add(dev)
    db.flush()
    db.add(
        AuditLog(
            actor=principal.email,
            actor_role=principal.role,
            action="DEVICE_REGISTERED",
            entity_type="DEVICE",
            entity_id=str(dev.id),
            details={"device_uid": dev.device_uid, "machine_code": machine.machine_code},
        )
    )
    db.commit()
    db.refresh(dev)
    return dev


@router.post("/{device_id}/heartbeat")
async def device_heartbeat(
    device_id: str,
    payload: DeviceHeartbeatIn,
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    dev = _find_device(db, device_id)
    if not dev:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found.")
    if not verify_api_key(api_key, dev.api_key_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid X-Device-API-Key.")

    now = datetime.now(timezone.utc)
    dev.last_heartbeat_at = now
    dev.connection_status = "ONLINE"
    dev.rssi_dbm = payload.rssi_dbm
    dev.pump_status = payload.pump_status
    dev.sensor_status = payload.sensor_status
    if payload.firmware_version:
        dev.firmware_version = payload.firmware_version

    if not dev.is_simulated:
        dev.hardware_verified = True
        machine = db.get(Machine, dev.machine_id)
        if machine and machine.status == "OFFLINE":
            machine.status = "AVAILABLE"

    db.commit()
    await ws_manager.broadcast(
        "device_heartbeat",
        {"device_id": str(dev.id), "device_uid": dev.device_uid, "status": "ONLINE", "timestamp": now.isoformat()},
    )
    return {"status": "ok", "device_id": str(dev.id), "device_uid": dev.device_uid, "timestamp": now.isoformat()}


@router.post("/{device_id}/telemetry", status_code=status.HTTP_201_CREATED)
async def device_telemetry(
    device_id: str,
    payload: DeviceTelemetryIn,
    api_key: str = Depends(extract_device_key),
    db: Session = Depends(get_db),
):
    """Ingest authenticated flow-sensor telemetry. Rejects missing/invalid API keys."""
    dev = _find_device(db, device_id)
    if not dev:
        raise HTTPException(status_code=404, detail=f"Device '{device_id}' not found.")
    if not verify_api_key(api_key, dev.api_key_hash):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid X-Device-API-Key.")

    machine = db.get(Machine, dev.machine_id)
    if not machine:
        raise HTTPException(status_code=404, detail="Linked machine not found.")

    tx: V2Transaction | None = None
    if payload.transaction_id:
        tx = db.get(V2Transaction, payload.transaction_id)
        if not tx:
            raise HTTPException(status_code=404, detail="Referenced transaction not found.")
        if tx.machine_id != machine.id:
            raise HTTPException(status_code=400, detail="Transaction does not belong to this device's machine.")

    from decimal import Decimal

    calc_litres = (
        round_litres(payload.delivered_litres)
        if payload.delivered_litres is not None
        else round_litres(
            (Decimal(payload.pulse_count) / Decimal(max(1, machine.pulses_per_litre))) * machine.calibration_factor
        )
    )
    is_sim = machine.operating_mode == "SIMULATION"

    row = SensorTelemetry(
        machine_id=machine.id,
        device_id=dev.id,
        transaction_id=tx.id if tx else None,
        delivered_litres=calc_litres,
        flow_rate_lpm=round_litres(payload.flow_rate_lpm),
        pulse_count=payload.pulse_count,
        pump_status=payload.pump_status,
        sensor_status=payload.sensor_status,
        is_simulated=is_sim,
        source="AUTHENTICATED_SIMULATOR" if is_sim else "ESP32_HARDWARE",
    )
    db.add(row)

    dev.current_flow_rate = round_litres(payload.flow_rate_lpm)
    dev.last_pulse_count = payload.pulse_count
    dev.pump_status = payload.pump_status
    dev.sensor_status = payload.sensor_status
    dev.connection_status = "ONLINE"
    dev.last_heartbeat_at = datetime.now(timezone.utc)
    if not is_sim:
        dev.hardware_verified = True
    if payload.tank_level_litres is not None:
        machine.tank_level_litres = round_money(payload.tank_level_litres)

    faults = evaluate_telemetry_faults(
        db=db,
        machine=machine,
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

    if tx and tx.status == "DISPENSING" and payload.sensor_status in {"OK", "CONNECTED"}:
        tx.delivered_litres = max(tx.delivered_litres, calc_litres)
        tx.final_pulse_count = max(tx.final_pulse_count, payload.pulse_count)
        tx.valid_telemetry_count += 1
        tx.sensor_verified = True

    db.commit()
    await ws_manager.broadcast(
        "device_telemetry",
        {
            "device_id": str(dev.id),
            "device_uid": dev.device_uid,
            "delivered_litres": str(calc_litres),
            "flow_rate_lpm": str(row.flow_rate_lpm),
            "pulse_count": row.pulse_count,
            "is_simulated": is_sim,
            "faults_triggered": [f.fault_code for f in faults],
        },
    )
    return {
        "id": str(row.id),
        "device_id": str(dev.id),
        "machine_code": machine.machine_code,
        "delivered_litres": str(calc_litres),
        "is_simulated": is_sim,
        "faults_triggered": [f.fault_code for f in faults],
    }
