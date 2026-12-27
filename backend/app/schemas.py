from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

OperatingMode = Literal["SIMULATION", "HARDWARE"]
PaymentMethod = Literal["DEMO_UPI", "DEMO_CARD", "DEMO_WALLET"]


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    name: str
    location: str
    operating_mode: str
    operational_status: str
    sensor_status: str
    pump_status: str
    tank_capacity_litres: Decimal
    tank_level_litres: Decimal
    pulses_per_litre: int
    firmware_version: str
    hardware_verified: bool
    current_flow_rate: Decimal
    last_pulse_count: int
    last_seen_at: datetime | None
    is_demo: bool
    created_at: datetime
    updated_at: datetime


class TelemetryIn(BaseModel):
    transaction_id: str | None = None
    delivered_litres: Decimal = Field(ge=0, le=1000)
    flow_rate: Decimal = Field(ge=0, le=100)
    pulse_count: int = Field(ge=0)
    pump_status: Literal["IDLE", "RUNNING", "FAULT"]
    sensor_status: Literal["OK", "CONNECTED", "FAULT", "STALE"]
    timestamp: datetime | None = None
    tank_level_litres: Decimal | None = Field(default=None, ge=0, le=10000)


class TelemetryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    device_id: str
    transaction_id: str | None
    delivered_litres: Decimal
    flow_rate: Decimal
    pulse_count: int
    pump_status: str
    sensor_status: str
    is_simulated: bool
    source: str
    timestamp: datetime


class PaymentIn(BaseModel):
    method: PaymentMethod = "DEMO_UPI"
    confirm_demo_mode: bool = True


class PaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    transaction_id: str
    amount: Decimal
    currency: str
    method: str
    provider: str
    status: str
    reference_id: str
    is_demo: bool
    note: str
    created_at: datetime


class RefundOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    transaction_id: str
    payment_id: str | None
    amount_due: Decimal
    amount_processed: Decimal
    status: str
    reason: str
    reference_id: str | None
    is_demo: bool
    created_at: datetime
    processed_at: datetime | None


class TransactionCreate(BaseModel):
    device_id: str = Field(min_length=2, max_length=40)
    requested_litres: Decimal = Field(gt=0, le=100)
    customer_name: str | None = "Demo Customer"
    customer_email: str | None = "customer@demo.proofvend.local"


class TransactionSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    user_id: str
    device_id: str
    status: str
    mode: str
    is_demo: bool
    requested_litres: Decimal
    price_per_litre: Decimal
    estimated_amount: Decimal
    amount_paid: Decimal
    delivered_litres: Decimal
    actual_charge: Decimal
    refund_due: Decimal
    refund_processed: Decimal
    valid_telemetry_count: int
    final_pulse_count: int
    avg_flow_rate: Decimal
    completion_reason: str | None
    created_at: datetime
    paid_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    cancelled_at: datetime | None
    updated_at: datetime


class TransactionDetailOut(TransactionSummaryOut):
    payment: PaymentOut | None = None
    refund: RefundOut | None = None
    device: DeviceOut | None = None
    telemetry: list[TelemetryOut] = Field(default_factory=list)


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    device_id: str | None
    transaction_id: str | None
    severity: str
    alert_type: str
    message: str
    is_resolved: bool
    is_demo: bool
    created_at: datetime
    resolved_at: datetime | None
