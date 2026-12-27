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

TEST_JWT_SECRET = "phase5-test-supabase-hs256-secret-32chars!"
TEST_RZP_KEY = "rzp_test_mock_key_123"
TEST_RZP_SECRET = "mock_razorpay_secret_xyz"
TEST_RZP_WEBHOOK_SECRET = "mock_webhook_secret_abc"

os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["RAZORPAY_KEY_ID"] = TEST_RZP_KEY
os.environ["RAZORPAY_KEY_SECRET"] = TEST_RZP_SECRET
os.environ["RAZORPAY_WEBHOOK_SECRET"] = TEST_RZP_WEBHOOK_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["SIM_DEVICE_API_KEY"] = "p5_sim_device_key_999"

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402
from app.services import razorpay_service  # noqa: E402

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
    return hmac.new(
        TEST_RZP_SECRET.encode("utf-8"),
        f"{order_id}|{payment_id}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _sign_webhook(raw_body: bytes) -> str:
    return hmac.new(
        TEST_RZP_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def _mock_order(monkeypatch, order_id: str):
    def fake_create_order(amount_inr, receipt, notes=None):
        return razorpay_service.RazorpayOrderResult(
            provider="RAZORPAY_TEST",
            order_id=order_id,
            amount=amount_inr,
            amount_paise=razorpay_service.to_paise(amount_inr),
            currency="INR",
            is_demo=False,
            key_id_public=TEST_RZP_KEY,
            note="Mocked Razorpay Test Mode order for unit test.",
        )

    import app.routers.payments_phase5 as p5
    monkeypatch.setattr(p5, "create_razorpay_order", fake_create_order)


def test_order_signature_valid_invalid_and_cancel(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('p5buyer@test.local', 'CUSTOMER')}"}
    other = {"Authorization": f"Bearer {_jwt('intruder@test.local', 'CUSTOMER')}"}

    # 1. Create tx + order
    tx = client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": 5}, headers=cust).json()
    _mock_order(monkeypatch, "order_test_valid_001")
    r_ord = client.post("/api/payments/orders", json={"transaction_id": tx["id"]}, headers=cust)
    assert r_ord.status_code == 201
    order_id = r_ord.json()["payment"]["gateway_order_id"]
    assert r_ord.json()["checkout"]["key_id"] == TEST_RZP_KEY

    # Ownership check blocks intruder
    assert client.post("/api/payments/verify", json={"razorpay_order_id": order_id, "razorpay_payment_id": "pay_1", "razorpay_signature": "bad"}, headers=other).status_code == 403

    # 2. Invalid signature rejected -> 400
    r_bad = client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": order_id, "razorpay_payment_id": "pay_bad_001", "razorpay_signature": "deadbeef"},
        headers=cust,
    )
    assert r_bad.status_code == 400

    # 3. Valid signature accepted -> 200
    tx2 = client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": 5}, headers=cust).json()
    _mock_order(monkeypatch, "order_test_valid_002")
    r_ord2 = client.post("/api/payments/orders", json={"transaction_id": tx2["id"]}, headers=cust)
    oid2 = r_ord2.json()["payment"]["gateway_order_id"]
    sig = _sign_payment(oid2, "pay_test_ok_002")
    r_ok = client.post(
        "/api/payments/verify",
        json={"razorpay_order_id": oid2, "razorpay_payment_id": "pay_test_ok_002", "razorpay_signature": sig},
        headers=cust,
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["payment"]["signature_verified"] is True
    assert r_ok.json()["payment"]["status"] == "CAPTURED"

    # 4. Payment cancellation flow
    tx3 = client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": 2}, headers=cust).json()
    _mock_order(monkeypatch, "order_test_cancel_003")
    oid3 = client.post("/api/payments/orders", json={"transaction_id": tx3["id"]}, headers=cust).json()["payment"]["gateway_order_id"]
    r_can = client.post(f"/api/payments/orders/{oid3}/cancel", headers=cust)
    assert r_can.status_code == 200
    assert r_can.json()["status"] == "FAILED"


def test_billing_full_partial_zero_and_refund_lifecycle(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('bill@test.local', 'CUSTOMER')}"}
    op = {"Authorization": f"Bearer {_jwt('op@test.local', 'OPERATOR')}"}
    dev_hdr = {"X-Device-API-Key": "p5_sim_device_key_999"}

    def _create_paid_tx(order_id: str, pay_id: str, litres: int) -> str:
        tx = client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": litres}, headers=cust).json()
        _mock_order(monkeypatch, order_id)
        client.post("/api/payments/orders", json={"transaction_id": tx["id"]}, headers=cust)
        client.post(
            "/api/payments/verify",
            json={"razorpay_order_id": order_id, "razorpay_payment_id": pay_id, "razorpay_signature": _sign_payment(order_id, pay_id)},
            headers=cust,
        )
        return tx["id"]

    # 5. Full delivery -> NOT_ELIGIBLE
    tx_full = _create_paid_tx("order_full_1", "pay_full_1", 5)
    client.post(
        "/api/devices/ESP32-SIM-01/telemetry",
        json={"transaction_id": tx_full, "pulse_count": 2250, "flow_rate_lpm": 5.0, "delivered_litres": 5.0, "pump_status": "IDLE", "sensor_status": "OK"},
        headers=dev_hdr,
    )
    r_full = client.post(f"/api/billing/finalize/{tx_full}", headers=op)
    assert r_full.status_code == 200
    assert r_full.json()["actual_charge"] == "10.00"
    assert r_full.json()["refund_due"] == "0.00"
    assert r_full.json()["refund_status"] == "NOT_ELIGIBLE"

    # Duplicate finalize blocked -> 409
    assert client.post(f"/api/billing/finalize/{tx_full}", headers=op).status_code == 409

    # 6. Partial delivery -> ELIGIBLE
    tx_part = _create_paid_tx("order_part_1", "pay_part_1", 5)
    client.post(
        "/api/devices/ESP32-SIM-01/telemetry",
        json={"transaction_id": tx_part, "pulse_count": 1462, "flow_rate_lpm": 4.8, "delivered_litres": 3.25, "pump_status": "IDLE", "sensor_status": "OK"},
        headers=dev_hdr,
    )
    r_part = client.post(f"/api/billing/finalize/{tx_part}", headers=op)
    assert r_part.status_code == 200
    assert r_part.json()["actual_charge"] == "6.50"
    assert r_part.json()["refund_due"] == "3.50"
    assert r_part.json()["refund_status"] == "ELIGIBLE"

    # 7. Zero delivery -> FULL refund ELIGIBLE
    tx_zero = _create_paid_tx("order_zero_1", "pay_zero_1", 5)
    r_zero = client.post(f"/api/billing/finalize/{tx_zero}", json={"allow_zero_delivery_refund": True}, headers=op)
    assert r_zero.status_code == 200
    assert r_zero.json()["refund_due"] == "10.00"
    assert r_zero.json()["refund_status"] == "ELIGIBLE"

    # 8. Provider refund success + idempotent replay
    all_refs = client.get("/api/refunds", headers=op).json()
    part_ref = next(r for r in all_refs if r["transaction_id"] == tx_part)
    zero_ref = next(r for r in all_refs if r["transaction_id"] == tx_zero)

    import app.routers.payments_phase5 as p5
    monkeypatch.setattr(
        p5,
        "issue_razorpay_refund",
        lambda payment_id, amount_inr, idempotency_key, reason: razorpay_service.RazorpayRefundResult(
            refund_id="rfnd_test_mock_001", status="PROCESSED", amount=amount_inr, is_demo=False, note="Mock confirmed"
        ),
    )
    r_proc = client.post(f"/api/refunds/{part_ref['id']}/process", headers=op)
    assert r_proc.status_code == 200
    assert r_proc.json()["refund"]["status"] == "PROCESSED"
    r_replay = client.post(f"/api/refunds/{part_ref['id']}/process", headers=op)
    assert r_replay.json().get("idempotent_replay") is True

    # 9. Provider refund failure -> FAILED + retry_count=1
    def _boom(**_kw):
        raise RuntimeError("Gateway timeout")
    monkeypatch.setattr(p5, "issue_razorpay_refund", _boom)
    r_fail = client.post(f"/api/refunds/{zero_ref['id']}/process", headers=op)
    assert r_fail.status_code == 200
    assert r_fail.json()["refund"]["status"] == "FAILED"
    assert r_fail.json()["refund"]["retry_count"] == 1


def test_webhook_signature_and_replay_protection(client: TestClient, monkeypatch):
    cust = {"Authorization": f"Bearer {_jwt('wh@test.local', 'CUSTOMER')}"}
    tx = client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": 2}, headers=cust).json()
    _mock_order(monkeypatch, "order_wh_001")
    client.post("/api/payments/orders", json={"transaction_id": tx["id"]}, headers=cust)

    payload = {
        "event": "payment.captured",
        "event_id": "evt_test_replay_001",
        "payload": {"payment": {"entity": {"order_id": "order_wh_001", "id": "pay_wh_001"}}},
    }
    raw = json.dumps(payload).encode("utf-8")

    # Bad signature -> 401
    assert client.post("/api/payments/webhook", content=raw, headers={"X-Razorpay-Signature": "bad"}).status_code == 401

    # Valid signature -> processed
    sig = _sign_webhook(raw)
    r1 = client.post(
        "/api/payments/webhook",
        content=raw,
        headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_test_replay_001"},
    )
    assert r1.status_code == 200
    assert r1.json()["status"] == "processed"

    # Replay same event_id -> ignored_duplicate
    r2 = client.post(
        "/api/payments/webhook",
        content=raw,
        headers={"X-Razorpay-Signature": sig, "X-Razorpay-Event-Id": "evt_test_replay_001"},
    )
    assert r2.status_code == 200
    assert r2.json()["status"] == "ignored_duplicate"
