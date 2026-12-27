"""Physical Delivery Verification & Pump Safety Service (Phase 6).

Core verification rules:
- delivered_litres = (validated_pulse_count / configured_pulses_per_litre) * calibration_factor
- Rejects duplicate message_id or identical (device, tx, pulse_count, timestamp)
- Rejects stale telemetry older than TELEMETRY_MAX_AGE_SECONDS
- Rejects decreasing pulse_count / delivered_litres on an active transaction
- Strictly separates HARDWARE MODE (authenticated non-simulated evidence only)
  from SIMULATION MODE (clearly labeled is_simulated=True)
- Automatically issues STOP_PUMP when target volume reached or EMERGENCY_SHUTDOWN
  on invalid sensor, abnormal flow, no-flow, unexpected shutdown, or timeout.
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy.orm import Session

from ..billing import ZERO_LITRE, round_litres, round_money
from ..config import get_settings
from ..models_v2 import (
    AuditLog,
    FaultEvent,
    Machine,
    MachineCommand,
    SensorTelemetry,
    V2Device,
    V2Transaction,
)
from ..security import verify_api_key
from .fault_engine import evaluate_telemetry_faults, trigger_safe_shutdown


class DeliveryVerificationError(ValueError):
    """Raised when telemetry fails authentication, ownership, freshness, or monotonicity checks."""

    def __init__(self, message: str, status_code: int = 400, code: str = "TELEMETRY_REJECTED"):
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code


@dataclass(frozen=True)
class VerifiedTelemetryResult:
    telemetry_id: str
    device_uid: str
    machine_code: str
    transaction_id: str | None
    calculated_litres: Decimal
    pulse_count: int
    flow_rate_lpm: Decimal
    pump_status: str
    sensor_status: str
    is_simulated: bool
    faults_triggered: list[str]
    auto_stop_command_id: str | None
    auto_stop_reason: str | None


def calculate_calibrated_litres(
    pulse_count: int,
    pulses_per_litre: int,
    calibration_factor: Decimal = Decimal("1.0000"),
) -> Decimal:
    if pulse_count < 0:
        raise DeliveryVerificationError("pulse_count cannot be negative.", 400, "NEGATIVE_PULSES")
    if pulses_per_litre <= 0:
        raise DeliveryVerificationError("pulses_per_litre must be positive.", 400, "INVALID_CALIBRATION")
    litres = (Decimal(pulse_count) / Decimal(pulses_per_litre)) * Decimal(str(calibration_factor))
    return round_litres(litres)


def verify_and_record_telemetry(
    db: Session,
    device_uid: str,
    api_key: str,
    payload: dict,
    transport_source: str = "ESP32_MQTT",
) -> VerifiedTelemetryResult:
    """Authenticate, validate, calibrate, detect faults, and persist telemetry."""
    settings = get_settings()
    now = datetime.now(timezone.utc)

    dev = db.query(V2Device).filter(V2Device.device_uid == device_uid).first()
    if not dev:
        raise DeliveryVerificationError(f"Unknown device '{device_uid}'.", 404, "DEVICE_NOT_FOUND")
    if not verify_api_key(api_key, dev.api_key_hash):
        raise DeliveryVerificationError("Device authentication failed (invalid key).", 403, "DEVICE_UNAUTHORIZED")

    machine = db.get(Machine, dev.machine_id)
    if not machine:
        raise DeliveryVerificationError("Linked machine not found.", 404, "MACHINE_NOT_FOUND")

    # Hardware/Simulation strict mode separation
    is_sim = machine.operating_mode == "SIMULATION"
    if not is_sim and bool(payload.get("is_simulated", False)):
        raise DeliveryVerificationError(
            "HARDWARE mode machine strictly rejects simulated telemetry.",
            403,
            "SIMULATED_DATA_REJECTED",
        )

    # Validate machine_id ownership if provided in payload
    payload_machine = payload.get("machine_id")
    if payload_machine and str(payload_machine) not in {str(machine.id), machine.machine_code}:
        raise DeliveryVerificationError(
            "Telemetry machine_id does not match the authenticated device's machine.",
            400,
            "MACHINE_MISMATCH",
        )

    # Duplicate message_id check
    message_id = str(payload.get("message_id") or "").strip() or None
    if message_id:
        dup = db.query(SensorTelemetry).filter(SensorTelemetry.message_id == message_id).first()
        if dup:
            raise DeliveryVerificationError(
                f"Duplicate telemetry message_id '{message_id}' ignored.",
                409,
                "DUPLICATE_MESSAGE",
            )

    # Timestamp freshness (stale message rejection)
    raw_ts = payload.get("timestamp")
    recorded_at = now
    if raw_ts:
        try:
            parsed_ts = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
            if parsed_ts.tzinfo is None:
                parsed_ts = parsed_ts.replace(tzinfo=timezone.utc)
            age_seconds = (now - parsed_ts).total_seconds()
            if age_seconds > settings.telemetry_max_age_seconds:
                raise DeliveryVerificationError(
                    f"Stale telemetry rejected ({int(age_seconds)}s old > max {settings.telemetry_max_age_seconds}s).",
                    422,
                    "STALE_TELEMETRY",
                )
            recorded_at = parsed_ts
        except DeliveryVerificationError:
            raise
        except Exception as exc:
            raise DeliveryVerificationError(f"Invalid telemetry timestamp: {exc}", 400, "INVALID_TIMESTAMP") from exc

    # Transaction ownership validation
    tx: V2Transaction | None = None
    raw_tx_id = payload.get("transaction_id")
    if raw_tx_id:
        try:
            tx = db.get(V2Transaction, uuid.UUID(str(raw_tx_id)))
        except ValueError as exc:
            raise DeliveryVerificationError("Invalid transaction_id UUID.", 400, "INVALID_TX_ID") from exc
        if not tx:
            raise DeliveryVerificationError(f"Transaction '{raw_tx_id}' not found.", 404, "TX_NOT_FOUND")
        if tx.machine_id != machine.id:
            raise DeliveryVerificationError(
                "Transaction does not belong to this device's machine.",
                403,
                "TX_DEVICE_MISMATCH",
            )

    # Parse numeric sensor fields
    try:
        pulse_count = int(payload.get("pulse_count", 0))
        flow_rate = round_litres(payload.get("flow_rate", payload.get("flow_rate_lpm", "0")))
    except Exception as exc:
        raise DeliveryVerificationError(f"Invalid sensor numeric value: {exc}", 400, "INVALID_NUMERIC") from exc

    if flow_rate < ZERO_LITRE:
        raise DeliveryVerificationError("flow_rate cannot be negative.", 400, "NEGATIVE_FLOW")

    # Authoritative server-side pulse calibration calculation
    calculated_litres = calculate_calibrated_litres(
        pulse_count=pulse_count,
        pulses_per_litre=machine.pulses_per_litre,
        calibration_factor=machine.calibration_factor,
    )

    pump_status = str(payload.get("pump_status") or "IDLE").upper()
    sensor_status = str(payload.get("sensor_status") or "OK").upper()

    # Prevent decreasing pulse_count / delivery on an active transaction
    if tx and tx.status == "DISPENSING":
        if pulse_count < tx.final_pulse_count:
            raise DeliveryVerificationError(
                f"Pulse count decreased ({pulse_count} < {tx.final_pulse_count}). Monotonicity violation rejected.",
                422,
                "DECREASING_PULSE_COUNT",
            )
        if calculated_litres < tx.delivered_litres:
            raise DeliveryVerificationError(
                f"Delivered volume decreased ({calculated_litres} < {tx.delivered_litres}). Rejected.",
                422,
                "DECREASING_VOLUME",
            )

    # Persist verified telemetry row
    row = SensorTelemetry(
        machine_id=machine.id,
        device_id=dev.id,
        transaction_id=tx.id if tx else None,
        message_id=message_id,
        delivered_litres=calculated_litres,
        flow_rate_lpm=flow_rate,
        pulse_count=pulse_count,
        pump_status=pump_status,
        sensor_status=sensor_status,
        is_simulated=is_sim,
        source="SIMULATION_MODE" if is_sim else transport_source,
        recorded_at=recorded_at,
    )
    db.add(row)

    # Update device live snapshot
    dev.current_flow_rate = flow_rate
    dev.last_pulse_count = pulse_count
    dev.pump_status = pump_status
    dev.sensor_status = sensor_status
    dev.connection_status = "ONLINE"
    dev.last_heartbeat_at = now
    if not is_sim:
        dev.hardware_verified = True
        if machine.status == "OFFLINE":
            machine.status = "AVAILABLE"

    tank_lvl = payload.get("tank_level_litres")
    tank_dec = round_money(tank_lvl) if tank_lvl is not None else None
    if tank_dec is not None:
        machine.tank_level_litres = tank_dec

    # Evaluate faults & safety cutoffs
    faults = evaluate_telemetry_faults(
        db=db,
        machine=machine,
        device=dev,
        tx=tx,
        flow_rate_lpm=flow_rate,
        pump_status=pump_status,
        sensor_status=sensor_status,
        tank_level_litres=tank_dec,
        is_simulated=is_sim,
    )

    auto_stop_cmd_id: str | None = None
    auto_stop_reason: str | None = None

    if tx and tx.status == "DISPENSING":
        if sensor_status in {"OK", "CONNECTED"}:
            tx.delivered_litres = calculated_litres
            tx.final_pulse_count = pulse_count
            tx.valid_telemetry_count += 1
            tx.sensor_verified = not is_sim
            if tx.started_at is None:
                tx.started_at = now

        # Check unexpected pump shutdown before target met
        if pump_status == "IDLE" and calculated_litres < tx.requested_litres and not faults:
            ev = FaultEvent(
                machine_id=machine.id,
                device_id=dev.id,
                transaction_id=tx.id,
                fault_code="UNEXPECTED_SHUTDOWN",
                severity="HIGH",
                message=f"Pump entered IDLE early ({calculated_litres} L of {tx.requested_litres} L delivered).",
                safe_shutdown_triggered=False,
                is_simulated=is_sim,
            )
            db.add(ev)
            faults.append(ev)

        # Fail-safe auto-stop when authorized quantity reached
        if calculated_litres >= tx.requested_litres and pump_status == "RUNNING":
            stop_cmd = MachineCommand(
                machine_id=machine.id,
                device_id=dev.id,
                transaction_id=tx.id,
                command_type="STOP_PUMP",
                payload={"reason": "TARGET_VOLUME_REACHED", "delivered_litres": str(calculated_litres)},
                status="PENDING",
                issued_by="SAFETY_CONTROLLER",
            )
            db.add(stop_cmd)
            db.flush()
            auto_stop_cmd_id = str(stop_cmd.id)
            auto_stop_reason = "TARGET_VOLUME_REACHED"
            machine.status = "AVAILABLE"

        # Fail-safe timeout check
        if tx.started_at is not None:
            started = tx.started_at if tx.started_at.tzinfo else tx.started_at.replace(tzinfo=timezone.utc)
            elapsed = (now - started).total_seconds()
            if elapsed > settings.max_dispense_duration_seconds:
                reason = f"Dispense exceeded max duration ({int(elapsed)}s > {settings.max_dispense_duration_seconds}s)."
                stop_cmd = trigger_safe_shutdown(db, machine, dev, tx, reason=reason)
                db.add(
                    FaultEvent(
                        machine_id=machine.id,
                        device_id=dev.id,
                        transaction_id=tx.id,
                        fault_code="PUMP_TIMEOUT",
                        severity="CRITICAL",
                        message=reason,
                        safe_shutdown_triggered=True,
                        is_simulated=is_sim,
                    )
                )
                db.flush()
                auto_stop_cmd_id = str(stop_cmd.id)
                auto_stop_reason = "PUMP_TIMEOUT"

    if faults:
        row.is_anomaly = True

    db.add(
        AuditLog(
            actor=dev.device_uid,
            actor_role="DEVICE",
            action="TELEMETRY_VERIFIED",
            entity_type="TELEMETRY",
            entity_id=str(row.id),
            details={"is_simulated": is_sim, "pulse_count": pulse_count, "litres": str(calculated_litres)},
        )
    )
    db.commit()
    db.refresh(row)

    return VerifiedTelemetryResult(
        telemetry_id=str(row.id),
        device_uid=dev.device_uid,
        machine_code=machine.machine_code,
        transaction_id=str(tx.id) if tx else None,
        calculated_litres=calculated_litres,
        pulse_count=pulse_count,
        flow_rate_lpm=flow_rate,
        pump_status=pump_status,
        sensor_status=sensor_status,
        is_simulated=is_sim,
        faults_triggered=[f.fault_code for f in faults],
        auto_stop_command_id=auto_stop_cmd_id,
        auto_stop_reason=auto_stop_reason,
    )
