"""ProofVend 2.0 Normalized Database Models (UUID Primary Keys).

Implements all 10 required domain models plus AuditLog:
1. V2User (v2_users)
2. Machine (machines)
3. V2Device (v2_devices)
4. V2Transaction (v2_transactions)
5. V2Payment (v2_payments)
6. V2Refund (v2_refunds)
7. SensorTelemetry (sensor_telemetry)
8. FaultEvent (fault_events)
9. Receipt (receipts)
10. MachineCommand (machine_commands)
+ AuditLog (audit_logs)

Tables use `v2_` prefix ONLY where a legacy v1 table already occupies the
name in local SQLite (`users`, `devices`, `transactions`, `payments`, `refunds`),
so existing v1 code and tests remain 100% intact. The Supabase PostgreSQL DDL
(`supabase/migrations/0001_proofvend_v2_schema.sql`) uses clean canonical names.
"""

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class V2User(Base):
    __tablename__ = "v2_users"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    supabase_uid: Mapped[str | None] = mapped_column(String(80), unique=True, index=True, nullable=True)
    email: Mapped[str] = mapped_column(String(180), unique=True, index=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    # CUSTOMER | OPERATOR | ADMIN
    role: Mapped[str] = mapped_column(String(24), default="CUSTOMER", nullable=False, index=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    __table_args__ = (
        CheckConstraint("role IN ('CUSTOMER','OPERATOR','ADMIN')", name="ck_v2_users_role"),
    )


class Machine(Base):
    __tablename__ = "machines"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    machine_code: Mapped[str] = mapped_column(String(40), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str] = mapped_column(String(200), nullable=False)
    qr_token: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)

    # SIMULATION | HARDWARE
    operating_mode: Mapped[str] = mapped_column(String(20), default="SIMULATION", nullable=False)
    # AVAILABLE | DISPENSING | OFFLINE | MAINTENANCE | DISABLED | FAULT_LOCKED
    status: Mapped[str] = mapped_column(String(24), default="AVAILABLE", nullable=False, index=True)
    is_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    price_per_litre: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("2.00"), nullable=False)
    tank_capacity_litres: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("500.00"), nullable=False)
    tank_level_litres: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("350.00"), nullable=False)
    pulses_per_litre: Mapped[int] = mapped_column(Integer, default=450, nullable=False)
    calibration_factor: Mapped[Decimal] = mapped_column(Numeric(8, 4), default=Decimal("1.0000"), nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    device: Mapped["V2Device | None"] = relationship(back_populates="machine", uselist=False)

    __table_args__ = (
        CheckConstraint("operating_mode IN ('SIMULATION','HARDWARE')", name="ck_machines_mode"),
        CheckConstraint(
            "status IN ('AVAILABLE','DISPENSING','OFFLINE','MAINTENANCE','DISABLED','FAULT_LOCKED')",
            name="ck_machines_status",
        ),
        CheckConstraint("price_per_litre > 0", name="ck_machines_price_pos"),
        CheckConstraint("tank_level_litres >= 0", name="ck_machines_tank_nonneg"),
    )


class V2Device(Base):
    __tablename__ = "v2_devices"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("machines.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    device_uid: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    hardware_model: Mapped[str] = mapped_column(String(64), default="ESP32-WROOM-32", nullable=False)
    firmware_version: Mapped[str] = mapped_column(String(48), default="v2.0.0-mqtt", nullable=False)
    mqtt_client_id: Mapped[str | None] = mapped_column(String(80), unique=True, nullable=True)

    # ONLINE | OFFLINE | DEGRADED | FAULT
    connection_status: Mapped[str] = mapped_column(String(24), default="OFFLINE", nullable=False)
    # CONNECTED | DISCONNECTED | CALIBRATING | FAULT
    sensor_status: Mapped[str] = mapped_column(String(24), default="DISCONNECTED", nullable=False)
    # IDLE | RUNNING | FAULT | SAFE_SHUTDOWN
    pump_status: Mapped[str] = mapped_column(String(24), default="IDLE", nullable=False)
    hardware_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    current_flow_rate: Mapped[Decimal] = mapped_column(Numeric(10, 3), default=Decimal("0.000"), nullable=False)
    last_pulse_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rssi_dbm: Mapped[int | None] = mapped_column(Integer, nullable=True)

    api_key_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    machine: Mapped["Machine"] = relationship(back_populates="device")


class V2Transaction(Base):
    __tablename__ = "v2_transactions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    reference_code: Mapped[str] = mapped_column(String(48), unique=True, index=True, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    machine_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("machines.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_devices.id", ondelete="SET NULL"), nullable=True, index=True
    )

    # CREATED | PAYMENT_PENDING | PAID | DISPENSING | COMPLETED | FAILED | CANCELLED | FAULT_STOPPED
    status: Mapped[str] = mapped_column(String(24), default="CREATED", nullable=False, index=True)
    mode: Mapped[str] = mapped_column(String(20), default="SIMULATION", nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    requested_litres: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    delivered_litres: Mapped[Decimal] = mapped_column(Numeric(10, 3), default=Decimal("0.000"), nullable=False)
    price_per_litre: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    estimated_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    actual_charge: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    refund_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    refund_processed: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)

    sensor_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    valid_telemetry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    final_pulse_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_flow_rate: Mapped[Decimal] = mapped_column(Numeric(10, 3), default=Decimal("0.000"), nullable=False)
    completion_reason: Mapped[str | None] = mapped_column(String(260), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    machine: Mapped["Machine"] = relationship()
    payment: Mapped["V2Payment | None"] = relationship(back_populates="transaction", uselist=False)
    refund: Mapped["V2Refund | None"] = relationship(back_populates="transaction", uselist=False)
    receipt: Mapped["Receipt | None"] = relationship(back_populates="transaction", uselist=False)
    telemetry_rows: Mapped[list["SensorTelemetry"]] = relationship(
        back_populates="transaction", order_by="SensorTelemetry.recorded_at.asc()"
    )
    faults: Mapped[list["FaultEvent"]] = relationship(back_populates="transaction")

    __table_args__ = (
        CheckConstraint("requested_litres > 0", name="ck_v2_tx_req_pos"),
        CheckConstraint("delivered_litres >= 0", name="ck_v2_tx_del_nonneg"),
        CheckConstraint("actual_charge >= 0", name="ck_v2_tx_charge_nonneg"),
        CheckConstraint("refund_due >= 0", name="ck_v2_tx_refund_nonneg"),
        CheckConstraint("actual_charge <= amount_paid OR amount_paid = 0", name="ck_v2_tx_charge_cap"),
        Index("ix_v2_tx_machine_status", "machine_id", "status"),
    )


class V2Payment(Base):
    __tablename__ = "v2_payments"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    provider: Mapped[str] = mapped_column(String(40), default="RAZORPAY_TEST", nullable=False)
    gateway_order_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    gateway_payment_id: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    signature_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    webhook_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(8), default="INR", nullable=False)
    # ORDER_CREATED | CAPTURED | FAILED | REFUNDED | DEMO_TEST_CAPTURED
    status: Mapped[str] = mapped_column(String(32), default="ORDER_CREATED", nullable=False, index=True)
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    raw_metadata: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    transaction: Mapped["V2Transaction"] = relationship(back_populates="payment")


class V2Refund(Base):
    __tablename__ = "v2_refunds"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_payments.id", ondelete="SET NULL"), nullable=True
    )
    idempotency_key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    # FULL | PARTIAL | NONE
    refund_type: Mapped[str] = mapped_column(String(16), default="PARTIAL", nullable=False)
    amount_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    amount_processed: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=Decimal("0.00"), nullable=False)
    # NOT_ELIGIBLE | ELIGIBLE | PENDING | PROCESSED | FAILED | DUE | DEMO_PROCESSED
    status: Mapped[str] = mapped_column(String(24), default="ELIGIBLE", nullable=False, index=True)
    gateway_refund_id: Mapped[str | None] = mapped_column(String(100), unique=True, nullable=True)
    reason: Mapped[str] = mapped_column(String(260), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    retry_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )

    transaction: Mapped["V2Transaction"] = relationship(back_populates="refund")

    __table_args__ = (
        CheckConstraint("amount_due >= 0", name="ck_v2_ref_due_nonneg"),
        CheckConstraint("amount_processed >= 0", name="ck_v2_ref_proc_nonneg"),
    )


class SensorTelemetry(Base):
    __tablename__ = "sensor_telemetry"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("machines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="SET NULL"), nullable=True, index=True
    )
    # Unique message_id for duplicate telemetry replay protection
    message_id: Mapped[str | None] = mapped_column(String(100), unique=True, index=True, nullable=True)

    delivered_litres: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    flow_rate_lpm: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    pulse_count: Mapped[int] = mapped_column(Integer, nullable=False)
    pump_status: Mapped[str] = mapped_column(String(24), nullable=False)
    sensor_status: Mapped[str] = mapped_column(String(24), nullable=False)
    is_anomaly: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    source: Mapped[str] = mapped_column(String(40), default="ESP32_MQTT", nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)

    transaction: Mapped["V2Transaction | None"] = relationship(back_populates="telemetry_rows")

    __table_args__ = (
        CheckConstraint("delivered_litres >= 0", name="ck_tel_del_nonneg"),
        CheckConstraint("flow_rate_lpm >= 0", name="ck_tel_flow_nonneg"),
        CheckConstraint("pulse_count >= 0", name="ck_tel_pulse_nonneg"),
    )


class FaultEvent(Base):
    __tablename__ = "fault_events"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("machines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_devices.id", ondelete="SET NULL"), nullable=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="SET NULL"), nullable=True, index=True
    )

    fault_code: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    # LOW | MEDIUM | HIGH | CRITICAL
    severity: Mapped[str] = mapped_column(String(16), nullable=False, index=True)
    # OPEN | ACKNOWLEDGED | RESOLVED
    status: Mapped[str] = mapped_column(String(20), default="OPEN", nullable=False, index=True)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    safe_shutdown_triggered: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    stop_command_dispatched: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_resolved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False, index=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    metadata_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(120), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)

    transaction: Mapped["V2Transaction | None"] = relationship(back_populates="faults")


class Receipt(Base):
    __tablename__ = "receipts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    receipt_number: Mapped[str] = mapped_column(String(48), unique=True, index=True, nullable=False)
    transaction_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="CASCADE"), unique=True, nullable=False, index=True
    )
    machine_code: Mapped[str] = mapped_column(String(40), nullable=False)
    device_uid: Mapped[str | None] = mapped_column(String(64), nullable=True)
    customer_email: Mapped[str | None] = mapped_column(String(180), nullable=True)

    requested_litres: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    delivered_litres: Mapped[Decimal] = mapped_column(Numeric(10, 3), nullable=False)
    price_per_litre: Mapped[Decimal] = mapped_column(Numeric(10, 2), default=Decimal("2.00"), nullable=False)
    amount_paid: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    actual_charge: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    refund_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    # VERIFIED | PARTIAL | FAILED | UNVERIFIED | SIMULATED
    verification_status: Mapped[str] = mapped_column(String(24), default="UNVERIFIED", nullable=False, index=True)
    sensor_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sensor_source: Mapped[str] = mapped_column(String(40), nullable=False)
    integrity_hash: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    delivery_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivery_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fault_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    refund_status: Mapped[str] = mapped_column(String(24), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    transaction: Mapped["V2Transaction"] = relationship(back_populates="receipt")


class ReceiptVerification(Base):
    __tablename__ = "receipt_verifications"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    receipt_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("receipts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    receipt_number: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    verified_ok: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    integrity_match: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    payment_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    sensor_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    verification_status: Mapped[str] = mapped_column(String(24), nullable=False)
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)


class MachineCommand(Base):
    __tablename__ = "machine_commands"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    machine_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("machines.id", ondelete="CASCADE"), nullable=False, index=True
    )
    device_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_devices.id", ondelete="SET NULL"), nullable=True, index=True
    )
    transaction_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("v2_transactions.id", ondelete="SET NULL"), nullable=True
    )

    # START_PUMP | STOP_PUMP | EMERGENCY_SHUTDOWN | RESET_FAULT | CALIBRATE | PING
    command_type: Mapped[str] = mapped_column(String(32), nullable=False)
    payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    # PENDING | PUBLISHED | ACKNOWLEDGED | FAILED | TIMEOUT
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    issued_by: Mapped[str] = mapped_column(String(120), default="SYSTEM", nullable=False)
    ack_message: Mapped[str | None] = mapped_column(String(240), nullable=True)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    actor: Mapped[str] = mapped_column(String(120), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(48), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(80), nullable=False)
    details: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False, index=True)
