# ProofVend 2.0 — Pay Only For What You Actually Receive

Complete IoT smart water vending platform upgraded to **ProofVend 2.0** architecture.

## Official Stack

- **Frontend (`web/`):** Next.js 14 (App Router), TypeScript, Tailwind CSS, Three.js / React Three Fiber, Framer Motion, Recharts, Supabase JS
- **Backend (`backend/`):** Python FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic migrations, ReportLab PDF receipts, QR PNG generation, Rate Limiting, WebSockets (`/ws/live`)
- **Database & Auth:** PostgreSQL / Supabase (`supabase/migrations/0001_proofvend_v2_schema.sql` with UUID PKs & RLS policies) + SQLite local fallback
- **IoT:** ESP32 + YF-S201 Flow Sensor + MQTT (`paho-mqtt` + `firmware/esp32_mqtt_controller.ino`)
- **Payments:** Razorpay Test Mode (server-side orders, HMAC-SHA256 signature & webhook verification, idempotent refunds) with explicit `DEMO_TEST_FALLBACK` when keys are unset
- **Simulation:** Wokwi ESP32 project (`wokwi/`) + controlled backend simulator (`is_simulated=true`)
- **Deployment:** Vercel (`web/vercel.json`) + Render (`render.yaml`)

> **Preservation Note:** The original `frontend/` directory is preserved intact as the legacy ProofVend v1 folder. `web/` is the official ProofVend 2.0 Next.js + R3F frontend.

---

## Run Locally

### 1. Backend

```powershell
cd backend
copy .env.example .env
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

### 2. Next.js 2.0 Frontend (`web/`)

```powershell
cd web
copy .env.example .env.local
npm install
npm run dev
```

*(If PowerShell ExecutionPolicy blocks `npm`, use `npm.cmd install` and `npm.cmd run dev`.)*

Open: http://localhost:3000  
Operator Console: http://localhost:3000/operator  
QR Scanner: http://localhost:3000/scan  
API Swagger Docs: http://localhost:8000/docs

---

## Key `/api/v2/*` Endpoints

| Module | Method & Path | Purpose |
| --- | --- | --- |
| 01 QR Access | `GET /api/v2/machines`, `GET /api/v2/machines/{code}`, `GET /api/v2/qr/verify/{token}`, `GET /api/v2/machines/{code}/qr.png`, `PATCH /api/v2/machines/{code}` | QR verification, PNG generation, machine enable/disable |
| 02 Payments | `POST /api/v2/payments/order`, `POST /api/v2/payments/verify`, `POST /api/v2/payments/webhook/razorpay` | Razorpay Test Mode order, HMAC verify, webhook |
| 03 IoT Controller | `POST /api/v2/devices/register`, `POST /api/v2/devices/{uid}/heartbeat`, `POST /api/v2/machines/{code}/commands`, `POST /api/v2/commands/{id}/ack` | Device lifecycle, MQTT command publish, ACK |
| 04 Telemetry | `POST /api/v2/devices/{uid}/telemetry`, `POST /api/v2/transactions/{id}/simulate-dispense` | Calibrated pulse ingestion & controlled simulation |
| 05 Refunds | `GET /api/v2/refunds`, `POST /api/v2/refunds/{id}/process` | Decimal refund calculation & idempotent processing |
| 06 Faults | `GET /api/v2/faults`, `POST /api/v2/faults/{id}/resolve` | 7 fault detectors + automatic safe shutdown |
| 07 Receipts | `GET /api/v2/receipts/{tx_id}`, `GET /api/v2/receipts/{tx_id}/pdf` | Persistent receipt JSON + PDF export |
| 08 Operator | `GET /api/v2/operator/overview`, `GET /api/v2/transactions` | RBAC-protected KPIs, machine health, audit logs |

---

## Database Setup (Supabase PostgreSQL)

1. Run `supabase/migrations/0001_proofvend_v2_schema.sql` in the Supabase SQL Editor.
2. Copy your Postgres connection string to `backend/.env` as `DATABASE_URL`.
3. Set `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_JWT_SECRET` in `backend/.env` and `AUTH_DEV_MODE=false` for production.
4. Set `NEXT_PUBLIC_SUPABASE_URL` and `NEXT_PUBLIC_SUPABASE_ANON_KEY` in `web/.env.local`.
5. Assign operator roles in Supabase **`app_metadata`** (NEVER `user_metadata`): `{"role": "ADMIN"}`.

---

## Automated Tests

```powershell
cd backend
.\.venv\Scripts\pytest.exe tests/test_v2_api.py -v
```
