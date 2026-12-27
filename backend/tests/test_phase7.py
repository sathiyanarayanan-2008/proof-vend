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

TEST_JWT_SECRET = "phase7-test-supabase-hs256-secret-32chars!"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"

from app.config import get_settings  # noqa: E402
from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models_v2 import FaultEvent, Machine, Receipt, ReceiptVerification, V2Device, V2Transaction, V2User  # noqa: E402
from app.services.fault_engine import apply_fault_response  # noqa: E402
from app.services.receipt_service import ensure_receipt  # noqa: E402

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


def test_fault_dedup_severity_offline_and_lifecycle(client: TestClient):
    op = {"Authorization": f"Bearer {_jwt('p7op@test.local', 'OPERATOR')}"}

    with SessionLocal() as db:
        hw = db.query(Machine).filter(Machine.machine_code == "PV-HW01").first()
        dev = db.query(V2Device).filter(V2Device.machine_id == hw.id).first()
        dev.connection_status = "OFFLINE"
        db.commit()

        # CRITICAL fault on OFFLINE device -> honest stop_command_dispatched=False
        ev1 = apply_fault_response(
            db, hw, dev, None, "FLOW_SENSOR_DISCONNECTED", "CRITICAL", "Sensor unplugged", is_simulated=False
        )
        assert ev1 is not None
        assert ev1.stop_command_dispatched is False
        assert hw.status == "FAULT_LOCKED"

        # Duplicate open fault prevented
        ev_dup = apply_fault_response(
            db, hw, dev, None, "FLOW_SENSOR_DISCONNECTED", "CRITICAL", "Sensor unplugged again", is_simulated=False
        )
        assert ev_dup is None

        # HIGH fault on online sim machine blocks new tx via MAINTENANCE
        sim = db.query(Machine).filter(Machine.machine_code == "PV-M01").first()
        sim_dev = db.query(V2Device).filter(V2Device.machine_id == sim.id).first()
        ev_high = apply_fault_response(db, sim, sim_dev, None, "ABNORMAL_FLOW", "HIGH", "High flow spike", is_simulated=True)
        assert ev_high is not None
        assert sim.status == "MAINTENANCE"
        db.commit()
        fault_id = str(ev1.id)

    # Acknowledge -> RESOLVED with required resolution_notes
    r_ack = client.post(f"/api/phase7/faults/{fault_id}/acknowledge", headers=op)
    assert r_ack.status_code == 200
    assert r_ack.json()["status"] == "ACKNOWLEDGED"

    r_res = client.post(
        f"/api/phase7/faults/{fault_id}/resolve",
        json={"resolution_notes": "Replaced sensor cable and verified pulse signal."},
        headers=op,
    )
    assert r_res.status_code == 200
    assert r_res.json()["status"] == "RESOLVED"
    assert r_res.json()["is_resolved"] is True

    # Summary KPIs endpoint
    r_list = client.get("/api/phase7/faults", headers=op)
    assert r_list.status_code == 200
    assert r_list.json()["summary"]["resolved"] >= 1


def test_receipt_statuses_ownership_public_verify_and_pdf(client: TestClient):
    tok_a = _jwt("owner7a@test.local", "CUSTOMER")
    tok_b = _jwt("owner7b@test.local", "CUSTOMER")
    hdr_a = {"Authorization": f"Bearer {tok_a}"}
    hdr_b = {"Authorization": f"Bearer {tok_b}"}
    op = {"Authorization": f"Bearer {_jwt('p7recop@test.local', 'OPERATOR')}"}

    # Sync owner A locally
    me_a = client.get("/api/auth/me", headers=hdr_a).json()
    owner_a_id = uuid.UUID(me_a["id"])

    with SessionLocal() as db:
        hw = db.query(Machine).filter(Machine.machine_code == "PV-HW01").first()
        sim = db.query(Machine).filter(Machine.machine_code == "PV-M02").first()

        def _make_tx(machine, is_sim, req, deliv, sensor_ok, status_str):
            paid = Decimal(str(req)) * Decimal("2.00")
            charge = Decimal(str(deliv)) * Decimal("2.00")
            tx = V2Transaction(
                reference_code=f"P7-{uuid.uuid4().hex[:8].upper()}",
                user_id=owner_a_id,
                machine_id=machine.id,
                status=status_str,
                mode="SIMULATION" if is_sim else "HARDWARE",
                is_simulated=is_sim,
                requested_litres=Decimal(str(req)),
                delivered_litres=Decimal(str(deliv)),
                price_per_litre=Decimal("2.00"),
                estimated_amount=paid,
                amount_paid=paid,
                actual_charge=charge,
                refund_due=paid - charge,
                sensor_verified=sensor_ok,
            )
            db.add(tx)
            db.flush()
            rcp = ensure_receipt(db, tx, customer_email="owner7a@test.local")
            return tx.id, rcp.receipt_number

        tx_ver, num_ver = _make_tx(hw, False, 2, 2, True, "COMPLETED")
        tx_part, num_part = _make_tx(hw, False, 5, 3, True, "COMPLETED")
        tx_fail, num_fail = _make_tx(hw, False, 2, 0, False, "FAILED")
        tx_sim, num_sim = _make_tx(sim, True, 2, 2, True, "COMPLETED")
        db.commit()

    # Check exact classification rules
    assert client.get(f"/api/receipts/{num_ver}", headers=hdr_a).json()["verification_status"] == "VERIFIED"
    r_part = client.get(f"/api/receipts/{num_part}", headers=hdr_a).json()
    assert r_part["verification_status"] == "PARTIAL"
    assert r_part["refund_amount"] == "4.00"
    assert client.get(f"/api/receipts/{num_fail}", headers=hdr_a).json()["verification_status"] == "FAILED"
    # Simulation telemetry NEVER becomes physically VERIFIED!
    assert client.get(f"/api/receipts/{num_sim}", headers=hdr_a).json()["verification_status"] == "SIMULATED"

    # Ownership enforced: Customer B blocked (403)
    assert client.get(f"/api/receipts/{num_ver}", headers=hdr_b).status_code == 403
    assert client.get(f"/api/receipts/{num_ver}/pdf", headers=hdr_b).status_code == 403

    # Owner A downloads PDF cleanly
    r_pdf = client.get(f"/api/receipts/{num_ver}/pdf", headers=hdr_a)
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF")

    # Public privacy-safe verification (no auth required, NO customer email leaked!)
    r_pub = client.get(f"/api/receipts/verify/{num_ver}")
    assert r_pub.status_code == 200
    pub = r_pub.json()
    assert pub["physically_verified"] is True
    assert pub["integrity_hash_valid"] is True
    assert "customer_email" not in pub
    assert "owner7a@test.local" not in r_pub.text

    # Public verification for SIMULATED receipt must report physically_verified=False
    r_pub_sim = client.get(f"/api/receipts/verify/{num_sim}")
    assert r_pub_sim.json()["physically_verified"] is False
    assert r_pub_sim.json()["is_simulated"] is True

    # Operator CSV export works
    r_csv = client.get("/api/exports/receipts.csv", headers=op)
    assert r_csv.status_code == 200
    assert "text/csv" in r_csv.headers["content-type"]
    assert "integrity_hash" in r_csv.text.splitlines()[0]

    # Verification audit rows logged
    with SessionLocal() as db:
        assert db.query(ReceiptVerification).count() >= 2
