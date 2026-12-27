from decimal import Decimal
import os
import tempfile

import pytest
from fastapi.testclient import TestClient

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["AUTH_DEV_MODE"] = "true"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["SIM_DEVICE_API_KEY"] = "test_sim_key_v2"
os.environ["HW_DEVICE_API_KEY"] = "test_hw_key_v2"

from app.billing import BillingError, calculate_final_billing  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_health_v2(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["version"] == "2.0.0"
    assert body["payment_mode"] == "DEMO_PAYMENT_MODE"


def test_billing_invariants():
    b = calculate_final_billing(Decimal("3.255"), Decimal("2.00"), Decimal("10.00"))
    assert b.actual_charge == Decimal("6.51")
    assert b.refund_due == Decimal("3.49")

    cap = calculate_final_billing(Decimal("6.000"), Decimal("2.00"), Decimal("10.00"))
    assert cap.actual_charge == Decimal("10.00")
    assert cap.refund_due == Decimal("0.00")
    assert cap.over_delivery_capped is True

    with pytest.raises(BillingError):
        calculate_final_billing(Decimal("-1.0"), Decimal("2.00"), Decimal("10.00"))


def test_module_01_qr_access_and_png(client: TestClient):
    r_ok = client.get("/api/v2/qr/verify/QR-PV-M01-SIM")
    assert r_ok.status_code == 200
    assert r_ok.json()["accessible"] is True

    r_bad = client.get("/api/v2/qr/verify/INVALID-QR-TOKEN")
    assert r_bad.status_code == 404

    r_png = client.get("/api/v2/machines/PV-M01/qr.png")
    assert r_png.status_code == 200
    assert r_png.headers["content-type"] == "image/png"
    assert r_png.content[:4] == b"\x89PNG"


def test_modules_02_04_05_07_end_to_end_simulation(client: TestClient):
    # Create payment order
    r_ord = client.post(
        "/api/v2/payments/order",
        json={"machine_code": "PV-M01", "requested_litres": 5},
    )
    assert r_ord.status_code == 201
    ord_data = r_ord.json()
    tx_id = ord_data["transaction_id"]
    assert ord_data["provider"] == "DEMO_TEST_FALLBACK"
    assert ord_data["amount"] == "10.00"

    # Must reject verification without explicit confirm_demo_fallback when Razorpay unset
    r_unconf = client.post(
        "/api/v2/payments/verify",
        json={"transaction_id": tx_id, "razorpay_order_id": ord_data["order_id"], "confirm_demo_fallback": False},
    )
    assert r_unconf.status_code == 400

    # Confirm demo fallback
    r_ver = client.post(
        "/api/v2/payments/verify",
        json={"transaction_id": tx_id, "razorpay_order_id": ord_data["order_id"], "confirm_demo_fallback": True},
    )
    assert r_ver.status_code == 200
    assert r_ver.json()["status"] == "PAID"

    # Duplicate verification prevented
    r_dup = client.post(
        "/api/v2/payments/verify",
        json={"transaction_id": tx_id, "razorpay_order_id": ord_data["order_id"], "confirm_demo_fallback": True},
    )
    assert r_dup.status_code == 409

    # Controlled simulation dispense (70% delivery -> ₹3.00 refund due)
    r_sim = client.post(
        f"/api/v2/transactions/{tx_id}/simulate-dispense",
        json={"delivery_ratio": 0.7},
    )
    assert r_sim.status_code == 200
    sim = r_sim.json()
    assert sim["delivered_litres"] == "3.500"
    assert sim["actual_charge"] == "7.00"
    assert sim["refund_due"] == "3.00"
    assert sim["receipt"] is not None

    # Idempotent refund execution
    refund_id = sim["refund"]["id"]
    r_ref1 = client.post(f"/api/v2/refunds/{refund_id}/process")
    assert r_ref1.status_code == 200
    assert r_ref1.json()["status"] == "DEMO_PROCESSED"

    r_ref2 = client.post(f"/api/v2/refunds/{refund_id}/process")
    assert r_ref2.status_code == 200
    assert r_ref2.json().get("idempotent_replay") is True

    # Receipt JSON + PDF download (Phase 7 rule: simulated telemetry is NEVER physically sensor_verified!)
    r_rcp = client.get(f"/api/v2/receipts/{tx_id}")
    assert r_rcp.status_code == 200
    assert r_rcp.json()["sensor_verified"] is False
    assert r_rcp.json()["sensor_source"] == "SIMULATED_TELEMETRY"

    r_pdf = client.get(f"/api/v2/receipts/{tx_id}/pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content.startswith(b"%PDF")


def test_module_03_06_hardware_auth_fault_and_safe_shutdown(client: TestClient):
    # Hardware device rejects unauthenticated heartbeat
    r_unauth = client.post("/api/v2/devices/ESP32-HW-01/heartbeat", json={})
    assert r_unauth.status_code == 401

    # Valid heartbeat brings hardware node online
    r_hb = client.post(
        "/api/v2/devices/ESP32-HW-01/heartbeat",
        json={"rssi_dbm": -55, "firmware_version": "v2.0.1-mqtt"},
        headers={"X-Device-API-Key": "test_hw_key_v2"},
    )
    assert r_hb.status_code == 200

    # Simulation endpoint must reject HARDWARE mode machine
    r_ord = client.post(
        "/api/v2/payments/order",
        json={"machine_code": "PV-HW01", "requested_litres": 2},
    )
    hw_tx_id = r_ord.json()["transaction_id"]
    client.post(
        "/api/v2/payments/verify",
        json={"transaction_id": hw_tx_id, "razorpay_order_id": r_ord.json()["order_id"], "confirm_demo_fallback": True},
    )
    r_forbid = client.post(
        f"/api/v2/transactions/{hw_tx_id}/simulate-dispense",
        json={"delivery_ratio": 0.9},
    )
    assert r_forbid.status_code == 403

    # Trigger FLOW_SENSOR_DISCONNECTED fault on real telemetry -> safe shutdown
    r_tel = client.post(
        "/api/v2/devices/ESP32-HW-01/telemetry",
        json={
            "transaction_id": hw_tx_id,
            "pulse_count": 450,
            "flow_rate_lpm": 0.0,
            "pump_status": "RUNNING",
            "sensor_status": "DISCONNECTED",
            "tank_level_litres": 12.0,
        },
        headers={"X-Device-API-Key": "test_hw_key_v2"},
    )
    assert r_tel.status_code == 201
    assert "FLOW_SENSOR_DISCONNECTED" in r_tel.json()["faults_triggered"]

    m = client.get("/api/v2/machines/PV-HW01").json()
    assert m["status"] == "FAULT_LOCKED"
    assert m["device"]["pump_status"] == "SAFE_SHUTDOWN"


def test_module_08_operator_overview_and_ws(client: TestClient):
    r = client.get("/api/v2/operator/overview")
    assert r.status_code == 200
    body = r.json()
    assert body["kpis"]["total_machines"] == 3
    assert len(body["audit_logs"]) >= 1

    with client.websocket_connect("/ws/live") as ws:
        assert ws.receive_json()["event"] == "connected"
        ws.send_text("ping")
        assert ws.receive_json()["event"] == "pong"
