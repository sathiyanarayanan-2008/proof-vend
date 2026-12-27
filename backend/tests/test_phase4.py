from datetime import datetime, timedelta, timezone
import os
import tempfile
import uuid

import jwt
import pytest
from fastapi.testclient import TestClient

_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()

TEST_JWT_SECRET = "phase4-test-supabase-hs256-secret-32chars!"
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp_db.name}"
os.environ["ENVIRONMENT"] = "development"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET
os.environ["AUTH_DEV_MODE"] = "false"
os.environ["SEED_DEMO_DATA"] = "true"

from app.config import get_settings  # noqa: E402
from app.main import app  # noqa: E402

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


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def test_operator_rbac_blocks_customers(client: TestClient):
    cust = {"Authorization": f"Bearer {_jwt('cust@test.local', 'CUSTOMER')}"}
    for path in [
        "/api/analytics/revenue",
        "/api/analytics/consumption",
        "/api/analytics/machines",
        "/api/faults",
        "/api/operator/transactions",
        "/api/exports/transactions.csv",
        "/api/exports/analytics.csv",
        "/api/exports/machines.csv",
    ]:
        assert client.get(path, headers=cust).status_code == 403, f"Expected 403 on {path}"
        assert client.get(path).status_code == 401, f"Expected 401 unauth on {path}"


def test_analytics_faults_pagination_and_details(client: TestClient):
    op = {"Authorization": f"Bearer {_jwt('op@test.local', 'OPERATOR')}"}

    for period in ("daily", "weekly", "monthly"):
        r = client.get(f"/api/analytics/revenue?period={period}", headers=op)
        assert r.status_code == 200
        assert r.json()["period"] == period
        assert len(r.json()["series"]) >= 1

    r_cons = client.get("/api/analytics/consumption?days=30", headers=op)
    assert r_cons.status_code == 200
    assert len(r_cons.json()["series"]) >= 1

    r_mach = client.get("/api/analytics/machines", headers=op)
    assert r_mach.status_code == 200
    machines = r_mach.json()["machines"]
    assert len(machines) == 3

    # Detailed machine diagnostics (pick seeded simulation machine PV-M01)
    sim_machine = next(m for m in machines if m["machine_code"] == "PV-M01")
    r_det = client.get(f"/api/machines/{sim_machine['id']}/details", headers=op)
    assert r_det.status_code == 200
    det = r_det.json()
    assert det["summary"]["total_transactions"] >= 1
    assert len(det["telemetry_history"]) >= 1

    # Paginated operator transactions
    r_tx = client.get("/api/operator/transactions?page=1&page_size=2", headers=op)
    assert r_tx.status_code == 200
    tx_body = r_tx.json()
    assert tx_body["total"] >= 5
    assert len(tx_body["items"]) == 2

    # Faults filter & resolve
    r_flt = client.get("/api/faults?resolved=false", headers=op)
    assert r_flt.status_code == 200
    items = r_flt.json()["items"]
    assert len(items) >= 1
    r_res = client.post(f"/api/faults/{items[0]['id']}/resolve", headers=op)
    assert r_res.status_code == 200
    assert r_res.json()["is_resolved"] is True


def test_real_csv_exports(client: TestClient):
    op = {"Authorization": f"Bearer {_jwt('op@test.local', 'OPERATOR')}"}

    for path, header_token in [
        ("/api/exports/transactions.csv", "transaction_id,reference_code"),
        ("/api/exports/analytics.csv?period=daily", "period,transactions"),
        ("/api/exports/machines.csv", "machine_id,machine_code"),
    ]:
        r = client.get(path, headers=op)
        assert r.status_code == 200
        assert "text/csv" in r.headers["content-type"]
        assert r.text.startswith(header_token)
        assert len(r.text.strip().splitlines()) >= 2
