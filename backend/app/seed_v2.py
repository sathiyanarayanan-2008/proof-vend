"""Idempotent seed data for ProofVend 2.0 normalized UUID models."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
import uuid

from sqlalchemy.orm import Session

from .billing import calculate_estimated_amount, calculate_final_billing, round_litres
from .config import get_settings
from .models_v2 import (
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
from .security import hash_api_key


def seed_v2_database(db: Session) -> None:
    settings = get_settings()
    if not settings.seed_demo_data:
        return
    if db.query(Machine).count() > 0:
        return

    now = datetime.now(timezone.utc)
    price = settings.default_price_per_litre

    # Seed users
    customer = V2User(
        email="customer@demo.proofvend.local",
        full_name="Aarav Mehta (Demo Customer)",
        phone="+91-90000-00001",
        role="CUSTOMER",
    )
    operator = V2User(
        email="operator@demo.proofvend.local",
        full_name="Priya Nair (Demo Operator)",
        phone="+91-90000-00002",
        role="ADMIN",
    )
    db.add_all([customer, operator])
    db.flush()

    # Seed 3 machines: 2 SIMULATION + 1 HARDWARE (ESP32 awaiting real connection)
    m_sim_1 = Machine(
        machine_code="PV-M01",
        name="Atrium Smart Dispenser (Simulated)",
        location="Innovation Hub • Ground Floor",
        qr_token="QR-PV-M01-SIM",
        operating_mode="SIMULATION",
        status="AVAILABLE",
        is_enabled=True,
        price_per_litre=price,
        tank_capacity_litres=Decimal("500.00"),
        tank_level_litres=Decimal("418.50"),
        pulses_per_litre=450,
    )
    m_sim_2 = Machine(
        machine_code="PV-M02",
        name="Metro Concourse Node (Simulated)",
        location="Central Metro Gate B • Kiosk 2",
        qr_token="QR-PV-M02-SIM",
        operating_mode="SIMULATION",
        status="AVAILABLE",
        is_enabled=True,
        price_per_litre=price,
        tank_capacity_litres=Decimal("300.00"),
        tank_level_litres=Decimal("42.00"),
        pulses_per_litre=450,
    )
    m_hw_1 = Machine(
        machine_code="PV-HW01",
        name="ESP32 Lab Prototype (Hardware Mode)",
        location="IoT Bench • Awaiting ESP32 + YF-S201",
        qr_token="QR-PV-HW01-ESP32",
        operating_mode="HARDWARE",
        status="OFFLINE",
        is_enabled=True,
        price_per_litre=price,
        tank_capacity_litres=Decimal("20.00"),
        tank_level_litres=Decimal("0.00"),
        pulses_per_litre=450,
    )
    db.add_all([m_sim_1, m_sim_2, m_hw_1])
    db.flush()

    # Seed linked devices
    d_sim_1 = V2Device(
        machine_id=m_sim_1.id,
        device_uid="ESP32-SIM-01",
        hardware_model="Wokwi-ESP32-SIM",
        firmware_version="v2.0.0-sim",
        mqtt_client_id="pv-sim-01",
        connection_status="ONLINE",
        sensor_status="CONNECTED",
        pump_status="IDLE",
        hardware_verified=False,
        last_heartbeat_at=now - timedelta(seconds=8),
        rssi_dbm=-48,
        api_key_hash=hash_api_key(settings.sim_device_api_key),
        is_simulated=True,
    )
    d_sim_2 = V2Device(
        machine_id=m_sim_2.id,
        device_uid="ESP32-SIM-02",
        hardware_model="Wokwi-ESP32-SIM",
        firmware_version="v2.0.0-sim",
        mqtt_client_id="pv-sim-02",
        connection_status="DEGRADED",
        sensor_status="CONNECTED",
        pump_status="IDLE",
        hardware_verified=False,
        last_heartbeat_at=now - timedelta(seconds=24),
        rssi_dbm=-67,
        api_key_hash=hash_api_key(settings.sim_device_api_key),
        is_simulated=True,
    )
    d_hw_1 = V2Device(
        machine_id=m_hw_1.id,
        device_uid="ESP32-HW-01",
        hardware_model="ESP32-WROOM-32",
        firmware_version="v2.0.0-mqtt-pending",
        mqtt_client_id="pv-esp32-hw-01",
        connection_status="OFFLINE",
        sensor_status="DISCONNECTED",
        pump_status="IDLE",
        hardware_verified=False,
        last_heartbeat_at=None,
        api_key_hash=hash_api_key(settings.hw_device_api_key),
        is_simulated=False,
    )
    db.add_all([d_sim_1, d_sim_2, d_hw_1])
    db.flush()

    # Seed historical demo transactions with payments, refunds, telemetry & receipts
    specs = [
        (4, m_sim_1, d_sim_1, Decimal("5.000"), Decimal("5.000"), True, "DEMO: Full delivery verified"),
        (3, m_sim_1, d_sim_1, Decimal("2.000"), Decimal("1.560"), False, "DEMO: Shortfall — partial refund due"),
        (2, m_sim_2, d_sim_2, Decimal("5.000"), Decimal("3.420"), True, "DEMO: Low tank early stop — refund processed"),
        (1, m_sim_2, d_sim_2, Decimal("2.000"), Decimal("0.000"), False, "DEMO: Pump fault shutdown — full refund due"),
        (0, m_sim_1, d_sim_1, Decimal("3.000"), Decimal("2.650"), False, "DEMO: Partial delivery — refund due"),
    ]

    for idx, (days_ago, machine, device, req_l, del_l, refund_done, reason) in enumerate(specs, start=1):
        ts = now - timedelta(days=days_ago, hours=idx)
        est = calculate_estimated_amount(req_l, price)
        bill = calculate_final_billing(del_l, price, est)
        tx = V2Transaction(
            reference_code=f"PV2-DEMO-{idx:04d}",
            user_id=customer.id,
            machine_id=machine.id,
            device_id=device.id,
            status="FAULT_STOPPED" if del_l == 0 else "COMPLETED",
            mode="SIMULATION",
            is_simulated=True,
            requested_litres=round_litres(req_l),
            delivered_litres=bill.delivered_litres,
            price_per_litre=price,
            estimated_amount=est,
            amount_paid=est,
            actual_charge=bill.actual_charge,
            refund_due=bill.refund_due,
            refund_processed=bill.refund_due if refund_done else Decimal("0.00"),
            sensor_verified=True,
            valid_telemetry_count=4 if del_l > 0 else 1,
            final_pulse_count=int((bill.delivered_litres * Decimal(machine.pulses_per_litre)).to_integral_value()),
            avg_flow_rate=Decimal("5.200") if del_l > 0 else Decimal("0.000"),
            completion_reason=reason,
            created_at=ts,
            paid_at=ts + timedelta(seconds=10),
            started_at=ts + timedelta(seconds=14),
            completed_at=ts + timedelta(seconds=62),
        )
        db.add(tx)
        db.flush()

        pay = V2Payment(
            transaction_id=tx.id,
            provider="DEMO_TEST_FALLBACK",
            gateway_order_id=f"order_demo_seed_{idx:04d}",
            gateway_payment_id=f"pay_demo_seed_{idx:04d}",
            signature_verified=False,
            webhook_verified=False,
            amount=est,
            currency="INR",
            status="DEMO_TEST_CAPTURED",
            idempotency_key=f"idem-pay-seed-{idx:04d}",
            is_demo=True,
            raw_metadata={"note": "Seeded demo payment — no real money transferred."},
            created_at=ts + timedelta(seconds=10),
        )
        db.add(pay)
        db.flush()

        ref_status = "NONE"
        if bill.refund_due > Decimal("0.00"):
            ref_type = "FULL" if bill.delivered_litres == 0 else "PARTIAL"
            ref_status = "DEMO_PROCESSED" if refund_done else "DUE"
            db.add(
                V2Refund(
                    transaction_id=tx.id,
                    payment_id=pay.id,
                    idempotency_key=f"idem-ref-seed-{idx:04d}",
                    refund_type=ref_type,
                    amount_due=bill.refund_due,
                    amount_processed=bill.refund_due if refund_done else Decimal("0.00"),
                    status=ref_status,
                    gateway_refund_id=f"rfnd_demo_seed_{idx:04d}" if refund_done else None,
                    reason=reason,
                    is_demo=True,
                    created_at=ts + timedelta(seconds=63),
                    processed_at=(ts + timedelta(minutes=2)) if refund_done else None,
                )
            )

        steps = 4 if del_l > 0 else 1
        for s in range(1, steps + 1):
            frac = Decimal(s) / Decimal(steps)
            v = round_litres(bill.delivered_litres * frac)
            db.add(
                SensorTelemetry(
                    machine_id=machine.id,
                    device_id=device.id,
                    transaction_id=tx.id,
                    delivered_litres=v,
                    flow_rate_lpm=Decimal("5.200") if (s < steps and del_l > 0) else Decimal("0.000"),
                    pulse_count=int((v * Decimal(machine.pulses_per_litre)).to_integral_value()),
                    pump_status="RUNNING" if (s < steps and del_l > 0) else "IDLE",
                    sensor_status="OK" if del_l > 0 else "FAULT",
                    is_anomaly=del_l == 0,
                    is_simulated=True,
                    source="DEMO_SEED_SIMULATOR",
                    recorded_at=ts + timedelta(seconds=14 + s * 10),
                )
            )

        if del_l == 0:
            db.add(
                FaultEvent(
                    machine_id=machine.id,
                    device_id=device.id,
                    transaction_id=tx.id,
                    fault_code="PUMP_FAILURE",
                    severity="CRITICAL",
                    message="[DEMO] Pump running with 0.00 L/min flow — safe shutdown executed and full refund marked DUE.",
                    safe_shutdown_triggered=True,
                    is_resolved=False,
                    is_simulated=True,
                    created_at=ts + timedelta(seconds=30),
                )
            )

        db.add(
            Receipt(
                receipt_number=f"PV-RCP-SEED-{idx:04d}",
                transaction_id=tx.id,
                machine_code=machine.machine_code,
                customer_email=customer.email,
                requested_litres=tx.requested_litres,
                delivered_litres=tx.delivered_litres,
                amount_paid=tx.amount_paid,
                actual_charge=tx.actual_charge,
                refund_amount=tx.refund_due,
                sensor_verified=True,
                sensor_source="SIMULATED_TELEMETRY",
                fault_summary="PUMP_FAILURE (CRITICAL)" if del_l == 0 else None,
                refund_status=ref_status,
                issued_at=ts + timedelta(seconds=64),
            )
        )

    db.add(
        FaultEvent(
            machine_id=m_sim_2.id,
            device_id=d_sim_2.id,
            fault_code="EMPTY_TANK",
            severity="MEDIUM",
            message="[DEMO] Tank level on PV-M02 is low (42.0 L / 300 L). Schedule refill.",
            safe_shutdown_triggered=False,
            is_resolved=False,
            is_simulated=True,
            created_at=now - timedelta(hours=2),
        )
    )
    db.add(
        MachineCommand(
            machine_id=m_sim_1.id,
            device_id=d_sim_1.id,
            command_type="PING",
            payload={"note": "Initial seeded health ping"},
            status="ACKNOWLEDGED",
            issued_by="SYSTEM",
            ack_message="OK (SIMULATED)",
            created_at=now - timedelta(minutes=5),
            acknowledged_at=now - timedelta(minutes=5) + timedelta(seconds=1),
        )
    )
    db.add(
        AuditLog(
            actor="SYSTEM",
            actor_role="SYSTEM",
            action="SEED_INITIALIZED",
            entity_type="PLATFORM",
            entity_id="proofvend-2.0",
            details={"machines": 3, "demo_transactions": len(specs)},
        )
    )
    db.commit()
