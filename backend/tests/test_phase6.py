from datetime import datetime, timedelta, timezone
from decimal import Decimal
import hashlib
import hmac
import json
import os
import tempfile
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()

TEST_JWT_SECRET = "phase6-test-supabase-hs256-secret-32chars!"
TEST_RZP_KEY = "rzp_test_p6_mock"
TEST_RZP_SECRET = "rzp_secret_p6_mock"
HW_KEY = "p6_hw_esp32_key_999"
SIM_KEY = "p6_sim_device_key_999"

os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["RAZORPAY_KEY_ID"] = TEST_RZP_KEY
os.environ["RAZORPAY_KEY_SECRET"] = TEST_RZP_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["HW_DEVICE_API_KEY"] = HW_KEY
os.environ["SIM_DEVICE_API_KEY"] = SIM_KEY
os.environ["MAX_DISPENSE_DURATION_SECONDS"] = "60"
os.environ["TELEMETRY_MAX_AGE_SECONDS"] = "120"

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models_v2 import V2Transaction  # noqa: E402
from app.services import razorpay_service  # noqa: E402
from app.services.delivery_verification import calculate_calibrated_litres  # noqa: E402
from app.services.mqtt_service import handle_incoming_mqtt_message, parse_device_topic  # noqa: E402

get_settings.cache_clear()


def _jwt(email: str, role: str = "CUSTOMER") -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "email": email,
            "aud": "authenticated",
            "exp": int((now + timedelta(minutes=30)).timestamp()),
            "app_metadata": {"role": role},
        },
        TEST_JWT_SECRET,
        algorithm="HS256",
    )


def _sign_payment(order_id: str, payment_id: str) -> str:
    return hmac.new(TEST_RZP_SECRET.encode(), f"{order_id}|{payment_id}".encode(), hashlib.sha256).hexdigest()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _make_verified_paid_tx(client, monkeypatch, machine_code: str, cust_hdr: dict, order_id: str, pay_id: str) -> str:
    tx = client.post("/api/transactions", json={"machine_id": machine_code, "requested_litres": 2}, headers=cust_hdr).json()
    import app.routers.payments_phase5 as p5
    monkeypatch.setattr(
        p5,
        "create_razorpay_order",
        lambda amount_inr, receipt, notes=None: razorpay_service.RazorpayOrderResult(
            provider="RAZORPAY_TEST",
            order_id=order_id,
            amount=amount_inr,
            amount_paise=razorpay_service.to_paise(amount_inr),
            currency="INR",
            is_demo=False,
            key_id_public=TEST_RZP_KEY,
            note="Mock order",
        ),
    )
    client.post("/api/payments/orders", json={"transaction_id": tx["id"]}, headers=cust_hdr)
    client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": order_id, "razorpay_payment_id": pay_id, "razorpay_signature": _sign_payment(order_id, pay_id)},
        headers=cust_hdr,
    )
    return tx["id"]


def test_calibration_and_topic_parser():
    assert calculate_calibrated_litres(900, 450, Decimal("1.0000")) == Decimal("2.000")
    assert calculate_calibrated_litres(450, 450, Decimal("1.0500")) == Decimal("1.050")
    assert parse_device_topic("proofvend/devices/ESP32-HW-01/telemetry") == ("ESP32-HW-01", "telemetry")
    assert parse_device_topic("proofvend/devices/ESP32-HW-01/commands") == ("ESP32-HW-01", "commands")
    assert parse_device_topic("bad/topic/foo") is None


def test_mqtt_auth_hardware_activation_and_verification_guards(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('p6cust@test.local', 'CUSTOMER')}"}
    op = {"Authorization": f"Bearer {_jwt('p6op@test.local', 'OPERATOR')}"}

    # MQTT unauthorized telemetry rejected
    r_bad = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": "wrong", "pulse_count": 100, "flow_rate": 4.0}).encode(),
    )
    assert r_bad["ok"] is False
    assert r_bad["error"] == "DEVICE_UNAUTHORIZED"

    # Simulated telemetry rejected on HARDWARE mode device
    r_sim_rej = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "pulse_count": 100, "flow_rate": 4.0, "is_simulated": True}).encode(),
    )
    assert r_sim_rej["ok"] is False
    assert r_sim_rej["error"] == "SIMULATED_DATA_REJECTED"

    # Bring hardware node ONLINE via authenticated MQTT status message
    r_on = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/status",
        json.dumps({"device_key": HW_KEY, "status": "ONLINE", "rssi_dbm": -50}).encode(),
    )
    assert r_on["ok"] is True
    assert r_on["connection_status"] == "ONLINE"

    # Unpaid transaction activation blocked
    unpaid = client.post("/api/transactions", json={"machine_id": "PV-HW01", "requested_litres": 2}, headers=cust).json()
    assert client.post(f"/api/iot/activate/{unpaid['id']}", headers=cust).status_code == 409

    # Create cryptographically verified PAID transaction & activate via backend
    tx_id = _make_verified_paid_tx(client, monkeypatch, "PV-HW01", cust, "ord_p6_hw_1", "pay_p6_hw_1")
    r_act = client.post(f"/api/iot/activate/{tx_id}", headers=cust)
    assert r_act.status_code == 200
    cmd_id = r_act.json()["command_id"]
    assert r_act.json()["command_type"] == "START_PUMP"

    # Device acknowledges activation via MQTT ack topic
    r_ack = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/ack",
        json.dumps({"device_key": HW_KEY, "command_id": cmd_id, "ack_message": "PUMP_ACTIVATED"}).encode(),
    )
    assert r_ack["ok"] is True
    assert r_ack["status"] == "ACKNOWLEDGED"

    # Cross-machine spoofed transaction mismatch rejected
    other_tx = _make_verified_paid_tx(client, monkeypatch, "PV-M01", cust, "ord_p6_sim_1", "pay_p6_sim_1")
    r_mismatch = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": other_tx, "pulse_count": 200, "flow_rate": 4.0}).encode(),
    )
    assert r_mismatch["ok"] is False
    assert r_mismatch["error"] == "TX_DEVICE_MISMATCH"

    # Stale timestamp rejected
    stale_ts = (datetime.now(timezone.utc) - timedelta(minutes=10)).isoformat()
    r_stale = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_id, "pulse_count": 450, "flow_rate": 5.0, "timestamp": stale_ts}).encode(),
    )
    assert r_stale["ok"] is False
    assert r_stale["error"] == "STALE_TELEMETRY"

    # Valid telemetry recorded (450 pulses @ 450 ppl = 1.000 L)
    r_t1 = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({
            "device_key": HW_KEY,
            "transaction_id": tx_id,
            "message_id": "msg-p6-001",
            "pulse_count": 450,
            "flow_rate": 5.0,
            "pump_status": "RUNNING",
            "sensor_status": "OK",
        }).encode(),
    )
    assert r_t1["ok"] is True
    assert r_t1["delivered_litres"] == "1.000"

    # Duplicate message_id rejected
    r_dup = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_id, "message_id": "msg-p6-001", "pulse_count": 450, "flow_rate": 5.0}).encode(),
    )
    assert r_dup["ok"] is False
    assert r_dup["error"] == "DUPLICATE_MESSAGE"

    # Decreasing pulse count rejected
    r_dec = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_id, "message_id": "msg-p6-002", "pulse_count": 200, "flow_rate": 5.0, "pump_status": "RUNNING", "sensor_status": "OK"}).encode(),
    )
    assert r_dec["ok"] is False
    assert r_dec["error"] == "DECREASING_PULSE_COUNT"

    # Target volume reached (900 pulses = 2.000 L) -> auto STOP_PUMP command!
    r_t2 = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_id, "message_id": "msg-p6-003", "pulse_count": 900, "flow_rate": 5.0, "pump_status": "RUNNING", "sensor_status": "OK"}).encode(),
    )
    assert r_t2["ok"] is True
    assert r_t2["auto_stop_reason"] == "TARGET_VOLUME_REACHED"

    # Simulation step strictly forbidden on HARDWARE mode device
    assert (
        client.post(
            "/api/iot/devices/ESP32-HW-01/simulate-step",
            json={"pulse_count": 1000},
            headers=op,
        ).status_code
        == 403
    )

    # Check IoT status API & WebSocket ping/pong
    r_stat = client.get("/api/iot/status", headers=op)
    assert r_stat.status_code == 200
    assert "proofvend/devices/{device_id}/commands" in r_stat.json()["mqtt"]["topics"]["commands"]

    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["event"] == "connected"
        ws.send_text("ping")
        assert ws.receive_json()["event"] == "pong"


def test_timeout_and_mqtt_lwt_disconnect_safety(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('p6safe@test.local', 'CUSTOMER')}"}
    op = {"Authorization": f"Bearer {_jwt('p6safeop@test.local', 'OPERATOR')}"}

    tx_id = _make_verified_paid_tx(client, monkeypatch, "PV-M01", cust, "ord_p6_to_1", "pay_p6_to_1")
    client.post(f"/api/iot/activate/{tx_id}", headers=cust)

    # Backdate started_at to simulate exceeding MAX_DISPENSE_DURATION_SECONDS
    with SessionLocal() as db:
        tx = db.get(V2Transaction, uuid.UUID(tx_id))
        tx.started_at = datetime.now(timezone.utc) - timedelta(seconds=240)
        db.commit()

    r_to = client.post(f"/api/iot/transactions/{tx_id}/check-timeout", headers=op)
    assert r_to.status_code == 200
    assert r_to.json()["timed_out"] is True

    # MQTT LWT OFFLINE marks device OFFLINE safely
    r_lwt = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/status",
        json.dumps({"status": "OFFLINE"}).encode(),
    )
    assert r_lwt["ok"] is True
    assert r_lwt["connection_status"] == "OFFLINE"
