"""Pydantic v2 request/response schemas for ProofVend 2.0 Phase 2 APIs."""

from datetime import datetime
from decimal import Decimal
from typing import Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


OperatingMode = Literal["SIMULATION", "HARDWARE"]
MachineStatus = Literal["AVAILABLE", "DISPENSING", "OFFLINE", "MAINTENANCE", "DISABLED", "FAULT_LOCKED"]
TxStatus = Literal[
    "CREATED",
    "PAYMENT_PENDING",
    "PAID",
    "DISPENSING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "FAULT_STOPPED",
]


# ---------------------------------------------------------------------------
# Auth Schemas (NOTE: no role field accepted from client on registration!)
# ---------------------------------------------------------------------------
class AuthRegisterIn(BaseModel):
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    full_name: str = Field(min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)


class AuthLoginIn(BaseModel):
    email: str = Field(min_length=5, max_length=180, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=1, max_length=128)


class UserProfileOut(BaseModel):
    id: uuid.UUID
    supabase_uid: str | None
    email: str
    full_name: str
    phone: str | None
    role: str
    is_active: bool
    auth_source: str
    created_at: datetime


class UserProfileUpdateIn(BaseModel):
    # Strictly excludes role, email, and is_active — customers can only edit name & phone
    full_name: str | None = Field(default=None, min_length=2, max_length=120)
    phone: str | None = Field(default=None, max_length=32)


# ---------------------------------------------------------------------------
# Machine & Device Schemas
# ---------------------------------------------------------------------------
class DeviceSummaryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    machine_id: uuid.UUID
    device_uid: str
    hardware_model: str
    firmware_version: str
    mqtt_client_id: str | None
    connection_status: str
    sensor_status: str
    pump_status: str
    hardware_verified: bool
    current_flow_rate: Decimal
    last_pulse_count: int
    last_heartbeat_at: datetime | None
    rssi_dbm: int | None
    is_simulated: bool
    created_at: datetime
    updated_at: datetime


class MachineCreateIn(BaseModel):
    machine_code: str = Field(min_length=3, max_length=40, pattern=r"^[A-Za-z0-9_-]+$")
    name: str = Field(min_length=2, max_length=120)
    location: str = Field(min_length=2, max_length=200)
    operating_mode: OperatingMode = "SIMULATION"
    price_per_litre: Decimal = Field(default=Decimal("2.00"), gt=0, le=1000)
    tank_capacity_litres: Decimal = Field(default=Decimal("500.00"), gt=0, le=50000)
    tank_level_litres: Decimal = Field(default=Decimal("0.00"), ge=0, le=50000)
    pulses_per_litre: int = Field(default=450, ge=50, le=5000)
    calibration_factor: Decimal = Field(default=Decimal("1.0000"), gt=0, le=5)
    is_enabled: bool = True


class MachinePatchIn(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    location: str | None = Field(default=None, min_length=2, max_length=200)
    operating_mode: OperatingMode | None = None
    status: MachineStatus | None = None
    is_enabled: bool | None = None
    price_per_litre: Decimal | None = Field(default=None, gt=0, le=1000)
    tank_level_litres: Decimal | None = Field(default=None, ge=0, le=50000)
    pulses_per_litre: int | None = Field(default=None, ge=50, le=5000)
    calibration_factor: Decimal | None = Field(default=None, gt=0, le=5)


class MachineOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    machine_code: str
    name: str
    location: str
    qr_token: str
    operating_mode: str
    status: str
    is_enabled: bool
    price_per_litre: Decimal
    tank_capacity_litres: Decimal
    tank_level_litres: Decimal
    pulses_per_litre: int
    calibration_factor: Decimal
    device: DeviceSummaryOut | None = None
    created_at: datetime
    updated_at: datetime


class DeviceRegisterIn(BaseModel):
    machine_id: str = Field(min_length=2, max_length=80, description="Machine UUID or machine_code")
    device_uid: str = Field(min_length=3, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    hardware_model: str = Field(default="ESP32-WROOM-32", max_length=64)
    firmware_version: str = Field(default="v2.0.0-mqtt", max_length=48)
    mqtt_client_id: str | None = Field(default=None, max_length=80)
    device_api_key: str = Field(min_length=12, max_length=128)


class DeviceHeartbeatIn(BaseModel):
    rssi_dbm: int | None = Field(default=None, ge=-120, le=0)
    firmware_version: str | None = Field(default=None, max_length=48)
    pump_status: Literal["IDLE", "RUNNING", "FAULT", "SAFE_SHUTDOWN"] = "IDLE"
    sensor_status: Literal["CONNECTED", "DISCONNECTED", "CALIBRATING", "FAULT", "OK"] = "CONNECTED"


class DeviceTelemetryIn(BaseModel):
    transaction_id: uuid.UUID | None = None
    pulse_count: int = Field(ge=0)
    flow_rate_lpm: Decimal = Field(ge=0, le=100)
    delivered_litres: Decimal | None = Field(default=None, ge=0, le=1000)
    pump_status: Literal["IDLE", "RUNNING", "FAULT", "SAFE_SHUTDOWN"] = "RUNNING"
    sensor_status: Literal["OK", "CONNECTED", "DISCONNECTED", "FAULT", "STALE"] = "OK"
    tank_level_litres: Decimal | None = Field(default=None, ge=0, le=50000)


# ---------------------------------------------------------------------------
# Transaction Schemas (NOTE: delivered_litres / refund_due NEVER accepted from client PATCH!)
# ---------------------------------------------------------------------------
class TransactionCreateIn(BaseModel):
    machine_id: str = Field(min_length=2, max_length=80, description="Machine UUID or machine_code")
    requested_litres: Decimal = Field(gt=0, le=100)


class TransactionPatchIn(BaseModel):
    status: TxStatus | None = None
    completion_reason: str | None = Field(default=None, max_length=260)


class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    reference_code: str
    user_id: uuid.UUID | None
    machine_id: uuid.UUID
    device_id: uuid.UUID | None
    status: str
    mode: str
    is_simulated: bool
    requested_litres: Decimal
    delivered_litres: Decimal
    price_per_litre: Decimal
    estimated_amount: Decimal
    amount_paid: Decimal
    actual_charge: Decimal
    refund_due: Decimal
    refund_processed: Decimal
    sensor_verified: bool
    valid_telemetry_count: int
    final_pulse_count: int
    avg_flow_rate: Decimal
    completion_reason: str | None
    created_at: datetime
    paid_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    updated_at: datetime
