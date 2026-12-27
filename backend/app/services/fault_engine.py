"""Intelligent Fault Detection & Severity-Tiered Response Engine (Phase 7).

Severity responses:
  - CRITICAL : Stop active pump via authenticated command ONLY when device is ONLINE/reachable.
               If communication is lost/OFFLINE, mark device OFFLINE and set
               stop_command_dispatched=False (NEVER pretend a stop command succeeded!).
               Lock machine status to FAULT_LOCKED.
  - HIGH     : Set machine MAINTENANCE (blocks new transactions until operator review).
  - MEDIUM   : Raise operator alert & monitor machine.
  - LOW      : Record incident for monitoring.

Deduplication:
  Prevents duplicate FaultEvent rows for the same ongoing incident (machine_id + fault_code
  where status != 'RESOLVED').
"""

from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from ..config import get_settings
from ..models_v2 import AuditLog, FaultEvent, Machine, MachineCommand, V2Device, V2Transaction

CRITICAL_FAULTS = {
    "FLOW_SENSOR_DISCONNECTED",
    "PUMP_FAILURE",
    "EMPTY_TANK",
    "PUMP_TIMEOUT",
    "DEVICE_DISCONNECTED",
    "MQTT_CONNECTION_LOST",
}


def _open_fault_exists(db: Session, machine_id, fault_code: str) -> bool:
    return (
        db.query(FaultEvent)
        .filter(
            FaultEvent.machine_id == machine_id,
            FaultEvent.fault_code == fault_code,
            FaultEvent.status != "RESOLVED",
        )
        .first()
        is not None
    )


def apply_fault_response(
    db: Session,
    machine: Machine,
    device: V2Device | None,
    tx: V2Transaction | None,
    fault_code: str,
    severity: str,
    message: str,
    is_simulated: bool,
    metadata: dict | None = None,
) -> FaultEvent | None:
    """Create deduplicated FaultEvent and apply severity-appropriate safety response."""
    if _open_fault_exists(db, machine.id, fault_code):
        return None

    sev = severity.upper()
    device_reachable = bool(device and device.connection_status == "ONLINE")
    stop_dispatched = False
    safe_shutdown = False

    if sev == "CRITICAL" or fault_code in CRITICAL_FAULTS:
        safe_shutdown = True
        machine.status = "FAULT_LOCKED"
        if device:
            if device_reachable:
                device.pump_status = "SAFE_SHUTDOWN"
                device.current_flow_rate = Decimal("0.000")
                cmd = MachineCommand(
                    machine_id=machine.id,
                    device_id=device.id,
                    transaction_id=tx.id if tx else None,
                    command_type="EMERGENCY_SHUTDOWN",
                    payload={"fault_code": fault_code, "reason": message},
                    status="PENDING",
                    issued_by="FAULT_ENGINE",
                )
                db.add(cmd)
                stop_dispatched = True
            else:
                # Honest offline behavior: NEVER pretend stop command reached hardware!
                device.connection_status = "OFFLINE"
                device.pump_status = "IDLE"
                stop_dispatched = False
    elif sev == "HIGH":
        if machine.status not in {"FAULT_LOCKED", "DISABLED"}:
            machine.status = "MAINTENANCE"

    ev = FaultEvent(
        machine_id=machine.id,
        device_id=device.id if device else None,
        transaction_id=tx.id if tx else None,
        fault_code=fault_code,
        severity=sev,
        status="OPEN",
        message=message,
        safe_shutdown_triggered=safe_shutdown,
        stop_command_dispatched=stop_dispatched,
        is_resolved=False,
        is_simulated=is_simulated,
        metadata_json=metadata,
    )
    db.add(ev)
    db.flush()
    db.add(
        AuditLog(
            actor="FAULT_ENGINE",
            actor_role="SYSTEM",
            action="FAULT_DETECTED",
            entity_type="MACHINE",
            entity_id=machine.machine_code,
            details={"fault_code": fault_code, "severity": sev, "stop_dispatched": stop_dispatched},
        )
    )
    return ev


def trigger_safe_shutdown(
    db: Session,
    machine: Machine,
    device: V2Device | None,
    tx: V2Transaction | None,
    reason: str,
) -> MachineCommand:
    machine.status = "FAULT_LOCKED"
    if device:
        device.pump_status = "SAFE_SHUTDOWN"
        device.current_flow_rate = Decimal("0.000")
        device.connection_status = "FAULT"

    cmd = MachineCommand(
        machine_id=machine.id,
        device_id=device.id if device else None,
        transaction_id=tx.id if tx else None,
        command_type="EMERGENCY_SHUTDOWN",
        payload={"reason": reason, "triggered_at": datetime.now(timezone.utc).isoformat()},
        status="PENDING",
        issued_by="FAULT_ENGINE",
    )
    db.add(cmd)
    return cmd


def evaluate_telemetry_faults(
    db: Session,
    machine: Machine,
    device: V2Device | None,
    tx: V2Transaction | None,
    flow_rate_lpm: Decimal,
    pump_status: str,
    sensor_status: str,
    tank_level_litres: Decimal | None,
    is_simulated: bool,
) -> list[FaultEvent]:
    settings = get_settings()
    candidates: list[tuple[str, str, str]] = []

    if sensor_status.upper() in {"FAULT", "DISCONNECTED", "STALE"}:
        candidates.append(
            ("FLOW_SENSOR_DISCONNECTED", "CRITICAL", f"Flow sensor reported '{sensor_status}' on {machine.machine_code}.")
        )
    if flow_rate_lpm > settings.max_flow_rate_lpm:
        candidates.append(
            ("ABNORMAL_FLOW", "HIGH", f"Abnormal flow {flow_rate_lpm} L/min exceeds limit ({settings.max_flow_rate_lpm} L/min).")
        )
    if pump_status.upper() == "RUNNING" and flow_rate_lpm < settings.min_expected_flow_lpm and tx is not None:
        candidates.append(
            ("NO_WATER_FLOW", "CRITICAL", f"Pump running with near-zero flow ({flow_rate_lpm} L/min) on {machine.machine_code}.")
        )
    if pump_status.upper() == "FAULT":
        candidates.append(
            ("PUMP_FAILURE", "CRITICAL", f"Pump driver reported FAULT on {machine.machine_code}.")
        )
    effective_tank = tank_level_litres if tank_level_litres is not None else machine.tank_level_litres
    if effective_tank <= settings.empty_tank_threshold_litres:
        candidates.append(
            ("EMPTY_TANK", "CRITICAL", f"Tank critically low ({effective_tank} L) on {machine.machine_code}.")
        )

    created: list[FaultEvent] = []
    for code, sev, msg in candidates:
        ev = apply_fault_response(
            db=db,
            machine=machine,
            device=device,
            tx=tx,
            fault_code=code,
            severity=sev,
            message=msg,
            is_simulated=is_simulated,
            metadata={"flow_rate_lpm": str(flow_rate_lpm), "pump_status": pump_status, "sensor_status": sensor_status},
        )
        if ev:
            created.append(ev)
    return created


def detect_unexpected_restart(
    db: Session,
    machine: Machine,
    device: V2Device,
    tx: V2Transaction | None,
    previous_pulses: int,
    new_pulses: int,
) -> FaultEvent | None:
    if new_pulses < previous_pulses and tx and tx.status == "DISPENSING":
        return apply_fault_response(
            db=db,
            machine=machine,
            device=device,
            tx=tx,
            fault_code="UNEXPECTED_DEVICE_RESTART",
            severity="HIGH",
            message=f"Pulse counter reset ({previous_pulses} -> {new_pulses}) during active dispense on {device.device_uid}.",
            is_simulated=device.is_simulated,
        )
    return None


def detect_delivery_mismatch(
    db: Session,
    machine: Machine,
    device: V2Device | None,
    tx: V2Transaction,
) -> FaultEvent | None:
    if tx.delivered_litres > tx.requested_litres * Decimal("1.10"):
        return apply_fault_response(
            db=db,
            machine=machine,
            device=device,
            tx=tx,
            fault_code="DELIVERY_MISMATCH",
            severity="MEDIUM",
            message=f"Delivered {tx.delivered_litres} L exceeds requested {tx.requested_litres} L by >10%.",
            is_simulated=tx.is_simulated,
        )
    return None


def check_stale_heartbeats(db: Session) -> list[FaultEvent]:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    events: list[FaultEvent] = []
    devices = (
        db.query(V2Device)
        .filter(V2Device.is_simulated.is_(False), V2Device.last_heartbeat_at.is_not(None))
        .all()
    )
    for dev in devices:
        last = dev.last_heartbeat_at
        if last is None:
            continue
        if last.tzinfo is None:
            last = last.replace(tzinfo=timezone.utc)
        age = (now - last).total_seconds()
        if age > settings.heartbeat_timeout_seconds and dev.connection_status == "ONLINE":
            dev.connection_status = "OFFLINE"
            machine = db.get(Machine, dev.machine_id)
            if machine:
                ev = apply_fault_response(
                    db=db,
                    machine=machine,
                    device=dev,
                    tx=None,
                    fault_code="MISSING_HEARTBEAT",
                    severity="HIGH",
                    message=f"No heartbeat from {dev.device_uid} for {int(age)}s (threshold {settings.heartbeat_timeout_seconds}s).",
                    is_simulated=False,
                )
                if ev:
                    events.append(ev)
    return events
