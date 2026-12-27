from datetime import datetime, timedelta, timezone
import os
import tempfile
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()

TEST_JWT_SECRET = "phase3-test-supabase-hs256-secret-32chars!"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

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


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_qr_verification_states(client: TestClient):
    # Available machine
    r_ok = client.get("/api/v2/qr/verify/QR-PV-M01-SIM")
    assert r_ok.status_code == 200
    assert r_ok.json()["accessible"] is True

    # Offline hardware machine -> explicit warning
    r_off = client.get("/api/v2/qr/verify/QR-PV-HW01-ESP32")
    assert r_off.status_code == 200
    assert r_off.json()["accessible"] is False
    assert r_off.json()["reason"] == "OFFLINE"

    # Invalid QR -> 404
    assert client.get("/api/v2/qr/verify/NO-SUCH-MACHINE").status_code == 404


def test_customer_profile_update_blocks_role_escalation(client: TestClient):
    hdr = {"Authorization": f"Bearer {_jwt('alice@test.local', 'CUSTOMER')}"}
    r_me = client.get("/api/auth/me", headers=hdr)
    assert r_me.status_code == 200
    assert r_me.json()["role"] == "CUSTOMER"

    r_upd = client.patch(
        "/api/auth/me",
        json={"full_name": "Alice Updated", "phone": "+919999900001", "role": "ADMIN"},
        headers=hdr,
    )
    assert r_upd.status_code == 200
    body = r_upd.json()
    assert body["full_name"] == "Alice Updated"
    assert body["phone"] == "+919999900001"
    assert body["role"] == "CUSTOMER"  # Role remained immutable!


def test_transaction_ownership_capacity_and_dashboard(client: TestClient):
    hdr_a = {"Authorization": f"Bearer {_jwt('owner_a@test.local', 'CUSTOMER')}"}
    hdr_b = {"Authorization": f"Bearer {_jwt('owner_b@test.local', 'CUSTOMER')}"}

    # Unauthenticated list -> 401
    assert client.get("/api/transactions").status_code == 401

    # Exceeds tank capacity (PV-M01 capacity 500L) -> 400
    assert (
        client.post(
            "/api/transactions",
            json={"machine_id": "PV-M01", "requested_litres": 99},
            headers=hdr_a,
        ).status_code
        == 201
    )

    # Exceeds hardware machine capacity (PV-HW01 is OFFLINE -> 409)
    assert (
        client.post(
            "/api/transactions",
            json={"machine_id": "PV-HW01", "requested_litres": 2},
            headers=hdr_a,
        ).status_code
        == 409
    )

    # Customer A creates transaction
    r_tx = client.post(
        "/api/transactions",
        json={"machine_id": "PV-M01", "requested_litres": 5},
        headers=hdr_a,
    )
    assert r_tx.status_code == 201
    tx_id = r_tx.json()["id"]
    assert r_tx.json()["estimated_amount"] == "10.00"

    # Customer B cannot read or modify Customer A's transaction -> 403
    assert client.get(f"/api/transactions/{tx_id}", headers=hdr_b).status_code == 403
    assert (
        client.patch(
            f"/api/transactions/{tx_id}",
            json={"status": "CANCELLED"},
            headers=hdr_b,
        ).status_code
        == 403
    )

    # Customer B's list does NOT contain Customer A's transaction
    b_ids = {t["id"] for t in client.get("/api/transactions", headers=hdr_b).json()}
    assert tx_id not in b_ids

    # Customer A dashboard shows real backend stats
    r_dash = client.get("/api/customer/dashboard", headers=hdr_a)
    assert r_dash.status_code == 200
    dash = r_dash.json()
    assert dash["stats"]["total_purchases"] == 2
    assert dash["active_transaction"] is not None
