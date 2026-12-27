from datetime import datetime, timedelta, timezone
from decimal import Decimal
import os
import tempfile
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()

TEST_JWT_SECRET = "test-supabase-hs256-secret-key-min-32-chars!"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["SUPABASE_URL"] = ""
os.environ["SUPABASE_ANON_KEY"] = ""
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"
os.environ["SIM_DEVICE_API_KEY"] = "phase2_sim_key_123"
os.environ["HW_DEVICE_API_KEY"] = "phase2_hw_key_123"

from app.config import get_settings  # noqa: E402
from app.database import check_db_connection  # noqa: E402
from app.main import app  # noqa: E402

get_settings.cache_clear()


def _make_jwt(
    email: str,
    app_role: str = "CUSTOMER",
    user_meta_role: str | None = None,
    expired: bool = False,
    secret: str = TEST_JWT_SECRET,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(uuid.uuid4()),
        "email": email,
        "aud": "authenticated",
        "exp": int((now - timedelta(minutes=5) if expired else now + timedelta(minutes=30)).timestamp()),
        "app_metadata": {"role": app_role},
    }
    if user_meta_role:
        payload["user_metadata"] = {"role": user_meta_role}
    return jwt.encode(payload, secret, algorithm="HS256")


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_database_connection_and_health(client: TestClient):
    ok, info = check_db_connection()
    assert ok is True
    assert info == "sqlite"

    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["database"]["connected"] is True
    assert body["auth"]["supabase_jwt_configured"] is True


def test_supabase_auth_honest_unconfigured_failure(client: TestClient):
    # Must NOT return fake success when SUPABASE_URL / SUPABASE_ANON_KEY are missing
    r_reg = client.post(
        "/api/auth/register",
        json={"email": "new@test.local", "password": "StrongPassword123", "full_name": "New User"},
    )
    assert r_reg.status_code == 503

    r_login = client.post(
        "/api/auth/login",
        json={"email": "new@test.local", "password": "StrongPassword123"},
    )
    assert r_login.status_code == 503


def test_jwt_verification_and_rbac(client: TestClient):
    # Missing token -> 401
    assert client.get("/api/auth/session").status_code == 401

    # Malformed header -> 401
    assert client.get("/api/auth/session", headers={"Authorization": "BadHeader"}).status_code == 401

    # Invalid signature -> 401
    bad_sig = _make_jwt("x@test.local", secret="completely-wrong-secret-key-000000")
    assert client.get("/api/auth/session", headers={"Authorization": f"Bearer {bad_sig}"}).status_code == 401

    # Expired token -> 401
    expired = _make_jwt("x@test.local", expired=True)
    assert client.get("/api/auth/session", headers={"Authorization": f"Bearer {expired}"}).status_code == 401

    # Valid customer trying to spoof ADMIN via user_metadata -> MUST stay CUSTOMER & get 403
    spoof_tok = _make_jwt("spoof@test.local", app_role="CUSTOMER", user_meta_role="ADMIN")
    r_me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {spoof_tok}"})
    assert r_me.status_code == 200
    assert r_me.json()["role"] == "CUSTOMER"

    r_forbid = client.post(
        "/api/machines",
        json={"machine_code": "PV-NOPE", "name": "Nope", "location": "Nowhere"},
        headers={"Authorization": f"Bearer {spoof_tok}"},
    )
    assert r_forbid.status_code == 403

    # Valid operator token -> allowed
    op_tok = _make_jwt("op@test.local", app_role="OPERATOR")
    r_sess = client.get("/api/auth/session", headers={"Authorization": f"Bearer {op_tok}"})
    assert r_sess.status_code == 200
    assert r_sess.json()["role"] == "OPERATOR"


def test_machine_crud_and_validation(client: TestClient):
    op_tok = _make_jwt("op@test.local", app_role="OPERATOR")
    hdr = {"Authorization": f"Bearer {op_tok}"}

    # Unauthenticated machine create -> 401
    assert (
        client.post(
            "/api/machines",
            json={"machine_code": "PV-UNAUTH", "name": "No", "location": "No"},
        ).status_code
        == 401
    )

    # Invalid tank level > capacity -> 400
    r_bad_tank = client.post(
        "/api/machines",
        json={
            "machine_code": "PV-BADTANK",
            "name": "Bad Tank",
            "location": "Lab",
            "tank_capacity_litres": 50,
            "tank_level_litres": 99,
        },
        headers=hdr,
    )
    assert r_bad_tank.status_code == 400

    # Valid creation
    r_create = client.post(
        "/api/machines",
        json={
            "machine_code": "PV-P2-LAB",
            "name": "Phase 2 Test Unit",
            "location": "QA Bench",
            "operating_mode": "HARDWARE",
            "tank_capacity_litres": 100,
            "tank_level_litres": 50,
        },
        headers=hdr,
    )
    assert r_create.status_code == 201
    machine = r_create.json()
    machine_id = machine["id"]
    assert machine["status"] == "OFFLINE"

    # Duplicate code -> 409
    r_dup = client.post(
        "/api/machines",
        json={"machine_code": "PV-P2-LAB", "name": "Dup", "location": "QA"},
        headers=hdr,
    )
    assert r_dup.status_code == 409

    # Get by UUID and code
    assert client.get(f"/api/machines/{machine_id}").status_code == 200
    assert client.get("/api/machines/PV-P2-LAB").status_code == 200
    assert client.get("/api/machines/DOES-NOT-EXIST").status_code == 404

    # Patch machine
    r_patch = client.patch(
        f"/api/machines/{machine_id}",
        json={"location": "QA Bench B", "tank_level_litres": 75},
        headers=hdr,
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["location"] == "QA Bench B"


def test_device_registration_auth_heartbeat_and_telemetry(client: TestClient):
    op_tok = _make_jwt("op@test.local", app_role="OPERATOR")
    op_hdr = {"Authorization": f"Bearer {op_tok}"}

    # Unauthenticated register -> 401
    r_unauth = client.post(
        "/api/devices/register",
        json={
            "machine_id": "PV-P2-LAB",
            "device_uid": "ESP32-P2-01",
            "device_api_key": "super-secret-device-key-99",
        },
    )
    assert r_unauth.status_code == 401

    # Register device
    r_reg = client.post(
        "/api/devices/register",
        json={
            "machine_id": "PV-P2-LAB",
            "device_uid": "ESP32-P2-01",
            "device_api_key": "super-secret-device-key-99",
        },
        headers=op_hdr,
    )
    assert r_reg.status_code == 201
    dev = r_reg.json()
    assert "api_key_hash" not in dev
    dev_id = dev["id"]

    # List & get
    assert len(client.get("/api/devices").json()) >= 4
    assert client.get(f"/api/devices/{dev_id}").status_code == 200

    # Heartbeat without key -> 401, wrong key -> 403
    assert client.post(f"/api/devices/{dev_id}/heartbeat", json={}).status_code == 401
    assert (
        client.post(
            f"/api/devices/{dev_id}/heartbeat",
            json={},
            headers={"X-Device-API-Key": "wrong-key"},
        ).status_code
        == 403
    )

    # Valid heartbeat -> 200
    r_hb = client.post(
        f"/api/devices/{dev_id}/heartbeat",
        json={"rssi_dbm": -52, "firmware_version": "v2.0.2"},
        headers={"X-Device-API-Key": "super-secret-device-key-99"},
    )
    assert r_hb.status_code == 200

    # Telemetry without key -> 401
    assert (
        client.post(
            f"/api/devices/{dev_id}/telemetry",
            json={"pulse_count": 450, "flow_rate_lpm": 4.2},
        ).status_code
        == 401
    )

    # Valid calibrated telemetry (450 pulses @ 450 PPL = 1.000 L)
    r_tel = client.post(
        f"/api/devices/{dev_id}/telemetry",
        json={"pulse_count": 450, "flow_rate_lpm": 4.2, "pump_status": "RUNNING", "sensor_status": "OK"},
        headers={"X-Device-API-Key": "super-secret-device-key-99"},
    )
    assert r_tel.status_code == 201
    assert r_tel.json()["delivered_litres"] == "1.000"
    assert r_tel.json()["is_simulated"] is False


def test_transaction_lifecycle_validation_and_analytics(client: TestClient):
    cust_tok = _make_jwt("buyer@test.local", app_role="CUSTOMER")
    cust_hdr = {"Authorization": f"Bearer {cust_tok}"}

    # Invalid negative litres -> 422
    assert (
        client.post("/api/transactions", json={"machine_id": "PV-M01", "requested_litres": -2}).status_code
        == 422
    )

    # Valid creation
    r_tx = client.post(
        "/api/transactions",
        json={"machine_id": "PV-M01", "requested_litres": 3},
        headers=cust_hdr,
    )
    assert r_tx.status_code == 201
    tx = r_tx.json()
    tx_id = tx["id"]
    assert tx["estimated_amount"] == "6.00"
    assert tx["status"] == "CREATED"

    # Fetch list & single (authenticated as owner)
    assert len(client.get("/api/transactions", headers=cust_hdr).json()) >= 1
    assert client.get(f"/api/transactions/{tx_id}", headers=cust_hdr).status_code == 200

    # Invalid state jump CREATED -> COMPLETED rejected with 409
    r_jump = client.patch(
        f"/api/transactions/{tx_id}",
        json={"status": "COMPLETED"},
        headers=cust_hdr,
    )
    assert r_jump.status_code == 409

    # Valid state jump CREATED -> CANCELLED
    r_cancel = client.patch(
        f"/api/transactions/{tx_id}",
        json={"status": "CANCELLED", "completion_reason": "User changed mind"},
        headers=cust_hdr,
    )
    assert r_cancel.status_code == 200
    assert r_cancel.json()["status"] == "CANCELLED"

    # Analytics overview
    r_ov = client.get("/api/analytics/overview")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["total_machines"] >= 4
    assert ov["total_transactions"] >= 6
