"""Idempotent v1 seed data (preserved alongside v2 normalized seed)."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy.orm import Session

from .billing import calculate_estimated_amount, calculate_final_billing, round_litres
from .config import get_settings
from .models import Alert, Device, Payment, Refund, Telemetry, Transaction, User
from .security import hash_api_key


def seed_database(db: Session) -> None:
    settings = get_settings()
    if not settings.seed_demo_data or db.query(Device).count() > 0:
        return

    now = datetime.now(timezone.utc)
    price = settings.default_price_per_litre

    customer = User(
        id="usr_demo_customer",
        name="Aarav Mehta (Demo)",
        email="customer@demo.proofvend.local",
        role="CUSTOMER",
        is_demo=True,
    )
    dev_sim = Device(
        id="PV-SIM-01",
        name="Campus Atrium Unit (Simulated)",
        location="Innovation Hub • Ground Floor",
        operating_mode="SIMULATION",
        operational_status="ONLINE",
        sensor_status="CONNECTED",
        pump_status="IDLE",
        tank_capacity_litres=Decimal("500.00"),
        tank_level_litres=Decimal("412.50"),
        pulses_per_litre=450,
        firmware_version="sim-engine-v1.0",
        api_key_hash=hash_api_key(settings.sim_device_api_key),
        is_demo=True,
    )
    dev_hw = Device(
        id="PV-ESP32-01",
        name="ESP32 Lab Prototype (Hardware Mode)",
        location="IoT Bench • Awaiting ESP32",
        operating_mode="HARDWARE",
        operational_status="OFFLINE",
        sensor_status="DISCONNECTED",
        pump_status="IDLE",
        tank_capacity_litres=Decimal("20.00"),
        tank_level_litres=Decimal("0.00"),
        pulses_per_litre=450,
        firmware_version="esp32-yf-s201-pending",
        api_key_hash=hash_api_key(settings.hw_device_api_key),
        is_demo=False,
    )
    db.add_all([customer, dev_sim, dev_hw])
    db.flush()

    est = calculate_estimated_amount(Decimal("5.000"), price)
    bill = calculate_final_billing(Decimal("4.200"), price, est)
    tx = Transaction(
        id="tx_demo_001",
        user_id=customer.id,
        device_id=dev_sim.id,
        status="COMPLETED",
        mode="SIMULATION",
        is_demo=True,
        requested_litres=round_litres(Decimal("5.000")),
        price_per_litre=price,
        estimated_amount=est,
        amount_paid=est,
        delivered_litres=bill.delivered_litres,
        actual_charge=bill.actual_charge,
        refund_due=bill.refund_due,
        valid_telemetry_count=2,
        final_pulse_count=1890,
        avg_flow_rate=Decimal("5.200"),
        completion_reason="DEMO seed transaction",
        created_at=now - timedelta(hours=2),
        completed_at=now - timedelta(hours=1, minutes=58),
    )
    db.add(tx)
    db.flush()
    db.add(
        Payment(
            id="pay_demo_001",
            transaction_id=tx.id,
            amount=est,
            reference_id="DEMO-PAY-SEED01",
            is_demo=True,
        )
    )
    db.add(
        Refund(
            id="ref_demo_001",
            transaction_id=tx.id,
            amount_due=bill.refund_due,
            status="DUE",
            reason="DEMO shortfall refund due",
            is_demo=True,
        )
    )
    db.add(
        Telemetry(
            device_id=dev_sim.id,
            transaction_id=tx.id,
            delivered_litres=Decimal("4.200"),
            flow_rate=Decimal("0.000"),
            pulse_count=1890,
            pump_status="IDLE",
            sensor_status="OK",
            is_simulated=True,
            source="DEMO_SEED",
        )
    )
    db.add(
        Alert(
            id="alt_hw_001",
            device_id=dev_hw.id,
            severity="INFO",
            alert_type="HARDWARE_AWAITING_CONNECTION",
            message="PV-ESP32-01 is in HARDWARE mode awaiting authenticated ESP32 telemetry.",
            is_demo=False,
        )
    )
    db.commit()
