"""Phase 8 End-to-End Integration Suite covering full 16-step customer & operator lifecycle."""

from datetime import datetime, timedelta, timezone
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

TEST_JWT_SECRET = "phase8-e2e-supabase-hs256-secret-32chars!!"
TEST_RZP_KEY = "rzp_test_p8_mock"
TEST_RZP_SECRET = "rzp_secret_p8_mock"
TEST_WH_SECRET = "wh_secret_p8_mock"
HW_KEY = "p8_hw_esp32_key_001"
SIM_KEY = "p8_sim_esp32_key_001"

os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["RAZORPAY_KEY_ID"] = TEST_RZP_KEY
os.environ["RAZORPAY_KEY_SECRET"] = TEST_RZP_SECRET
os.environ["RAZORPAY_WEBHOOK_SECRET"] = TEST_WH_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["HW_DEVICE_API_KEY"] = HW_KEY
os.environ["SIM_DEVICE_API_KEY"] = SIM_KEY

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services import razorpay_service  # noqa: E402
from app.services.mqtt_service import handle_incoming_mqtt_message  # noqa: E402

get_settings.cache_clear()


def _jwt(email: str, role: str) -> str:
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


def _sig(order_id: str, pay_id: str) -> str:
    return hmac.new(TEST_RZP_SECRET.encode(), f"{order_id}|{pay_id}".encode(), hashlib.sha256).hexdigest()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _mock_rzp(monkeypatch, order_id: str, refund_id: str = "rfnd_p8_mock_01"):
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
            note="Mocked Razorpay Test order",
        ),
    )
    monkeypatch.setattr(
        p5,
        "issue_razorpay_refund",
        lambda payment_id, amount_inr, idempotency_key, reason: razorpay_service.RazorpayRefundResult(
            refund_id=refund_id,
            status="PROCESSED",
            amount=amount_inr,
            is_demo=False,
            note="Mocked Razorpay Test refund",
        ),
    )


def test_security_headers_present(client: TestClient):
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"


def test_full_16_step_e2e_successful_partial_and_fault_journeys(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('e2e_customer@test.local', 'CUSTOMER')}"}
    op = {"Authorization": f"Bearer {_jwt('e2e_operator@test.local', 'OPERATOR')}"}

    # Ensure PV-HW01 starts ONLINE with 20L tank
    r_on = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/status",
        json.dumps({"device_key": HW_KEY, "status": "ONLINE", "rssi_dbm": -46}).encode(),
    )
    assert r_on["ok"] is True
    client.patch("/api/machines/PV-HW01", json={"tank_level_litres": 20, "status": "AVAILABLE"}, headers=op)

    # ---------- SCENARIO A: SUCCESSFUL FULL DELIVERY (2L -> 2L) ----------
    # 1. Customer session verified
    assert client.get("/api/auth/me", headers=cust).json()["role"] == "CUSTOMER"
    # 2-3. QR verification
    assert client.get("/api/v2/qr/verify/QR-PV-HW01-ESP32").json()["accessible"] is True
    # 4-5. Create tx
    tx_ok = client.post("/api/transactions", json={"machine_id": "PV-HW01", "requested_litres": 2}, headers=cust).json()
    tx_ok_id = tx_ok["id"]
    # 6-7. Order + HMAC verification
    _mock_rzp(monkeypatch, "ord_e2e_ok_1")
    client.post("/api/payments/orders", json={"transaction_id": tx_ok_id}, headers=cust)
    r_ver = client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": "ord_e2e_ok_1", "razorpay_payment_id": "pay_e2e_ok_1", "razorpay_signature": _sig("ord_e2e_ok_1", "pay_e2e_ok_1")},
        headers=cust,
    )
    assert r_ver.status_code == 200
    # 8-9. Payment-authorized activation + MQTT ACK
    act = client.post(f"/api/iot/activate/{tx_ok_id}", headers=cust)
    assert act.status_code == 200
    cmd_id = act.json()["command_id"]
    assert handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/ack",
        json.dumps({"device_key": HW_KEY, "command_id": cmd_id, "ack_message": "PUMP_ACTIVATED"}).encode(),
    )["ok"] is True
    # 10-11. Authenticated MQTT telemetry (900 pulses = 2.000 L) -> auto STOP_PUMP
    tel = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_ok_id, "message_id": "e2e-ok-1", "pulse_count": 900, "flow_rate": 4.8, "pump_status": "RUNNING", "sensor_status": "OK"}).encode(),
    )
    assert tel["ok"] is True
    assert tel["auto_stop_reason"] == "TARGET_VOLUME_REACHED"
    # 12-14. Finalize billing -> NOT_ELIGIBLE refund -> VERIFIED receipt + PDF + public verify
    fin = client.post(f"/api/billing/finalize/{tx_ok_id}", headers=op).json()
    assert fin["actual_charge"] == "4.00"
    assert fin["refund_due"] == "0.00"
    assert fin["refund_status"] == "NOT_ELIGIBLE"
    rcp = client.get(f"/api/receipts/{tx_ok_id}", headers=cust).json()
    assert rcp["verification_status"] == "VERIFIED"
    assert client.get(f"/api/receipts/{rcp['receipt_number']}/pdf", headers=cust).content.startswith(b"%PDF")
    pub = client.get(f"/api/receipts/verify/{rcp['receipt_number']}").json()
    assert pub["physically_verified"] is True
    assert "e2e_customer@test.local" not in json.dumps(pub)

    # ---------- SCENARIO B: PARTIAL DELIVERY (5L -> 3L => ₹4.00 REFUND) ----------
    tx_p = client.post("/api/transactions", json={"machine_id": "PV-HW01", "requested_litres": 5}, headers=cust).json()["id"]
    _mock_rzp(monkeypatch, "ord_e2e_part_1", refund_id="rfnd_e2e_part_1")
    client.post("/api/payments/orders", json={"transaction_id": tx_p}, headers=cust)
    client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": "ord_e2e_part_1", "razorpay_payment_id": "pay_e2e_part_1", "razorpay_signature": _sig("ord_e2e_part_1", "pay_e2e_part_1")},
        headers=cust,
    )
    client.post(f"/api/iot/activate/{tx_p}", headers=cust)
    handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_p, "message_id": "e2e-part-1", "pulse_count": 1350, "flow_rate": 4.2, "pump_status": "IDLE", "sensor_status": "OK"}).encode(),
    )
    fin_p = client.post(f"/api/billing/finalize/{tx_p}", headers=op).json()
    assert fin_p["actual_charge"] == "6.00"
    assert fin_p["refund_due"] == "4.00"
    assert fin_p["refund_status"] == "ELIGIBLE"
    rcp_p = client.get(f"/api/receipts/{tx_p}", headers=cust).json()
    assert rcp_p["verification_status"] == "PARTIAL"
    ref_p = next(r for r in client.get("/api/refunds", headers=op).json() if r["transaction_id"] == tx_p)
    assert client.post(f"/api/refunds/{ref_p['id']}/process", headers=op).json()["refund"]["status"] == "PROCESSED"

    # ---------- SCENARIO C: INTERRUPTED FAULT DELIVERY ----------
    client.patch("/api/machines/PV-HW01", json={"status": "AVAILABLE"}, headers=op)
    tx_f = client.post("/api/transactions", json={"machine_id": "PV-HW01", "requested_litres": 2}, headers=cust).json()["id"]
    _mock_rzp(monkeypatch, "ord_e2e_flt_1")
    client.post("/api/payments/orders", json={"transaction_id": tx_f}, headers=cust)
    client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": "ord_e2e_flt_1", "razorpay_payment_id": "pay_e2e_flt_1", "razorpay_signature": _sig("ord_e2e_flt_1", "pay_e2e_flt_1")},
        headers=cust,
    )
    client.post(f"/api/iot/activate/{tx_f}", headers=cust)
    tel_f = handle_incoming_mqtt_message(
        "proofvend/devices/ESP32-HW-01/telemetry",
        json.dumps({"device_key": HW_KEY, "transaction_id": tx_f, "message_id": "e2e-flt-1", "pulse_count": 0, "flow_rate": 0.0, "pump_status": "RUNNING", "sensor_status": "DISCONNECTED"}).encode(),
    )
    assert "FLOW_SENSOR_DISCONNECTED" in tel_f["faults_triggered"]
    assert client.get("/api/machines/PV-HW01").json()["status"] == "FAULT_LOCKED"

    # 15-16. Customer dashboard & Operator analytics/CSV reflect everything consistently
    dash = client.get("/api/customer/dashboard", headers=cust).json()
    assert dash["stats"]["total_purchases"] == 3
    assert len(client.get("/api/receipts", headers=cust).json()) == 2
    assert len(client.get("/api/payments", headers=cust).json()) == 3
    assert client.get("/api/exports/receipts.csv", headers=op).status_code == 200
    assert client.get("/api/analytics/payments", headers=op).json()["signature_verified_count"] == 3
