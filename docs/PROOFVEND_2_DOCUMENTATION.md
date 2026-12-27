# ProofVend 2.0 — Complete Project Documentation

## 1. Project Overview
**ProofVend 2.0** (*"Pay Only For What You Actually Receive"*) is a full-stack IoT smart water vending platform that eliminates blind prepay vending by metering delivered volume via Hall-effect flow sensor pulses, enforcing Decimal billing on the backend, computing exact refunds for shortfalls/faults, and issuing tamper-evident digital service receipts with public privacy-safe verification.

## 2. Problem Statement
Conventional water ATMs collect fixed upfront payments regardless of tank depletion, low pressure, pump stalls, sensor failure, or early interruption. Customers have no proof of how much water was dispensed and no automated mechanism to receive a refund for undelivered water.

## 3. Proposed Solution
ProofVend 2.0 links every vending kiosk to a registered QR code, server-verified digital payments (Razorpay Test Mode), payment-authorized ESP32 activation over MQTT, server-authoritative pulse calibration, automatic safety cutoffs, exact Decimal refund calculation, and SHA-256 hashed PDF service receipts.

## 4. System Architecture
```
Customer Mobile/Web (Next.js + Three.js/R3F)
    │  REST + WebSockets (/ws/live) + Supabase Auth JWT
    ▼
FastAPI Backend (Render) ◄─── Razorpay Test Mode Webhooks (HMAC)
    │  SQLAlchemy 2.0 + Alembic + Decimal Billing Engine
    ├──► PostgreSQL (Supabase) + RLS Policies
    └──► MQTT Broker (TLS) ◄───► ESP32 + Flow Sensor + Relay Driver
```

## 5. Eight Core Modules
1. **Smart QR Access** — Registered QR verification, URL/JSON/raw payload parsing, camera scanner (`html5-qrcode`), offline/active/disabled protection.
2. **Digital Payment Engine** — Razorpay Test Mode server orders, HMAC-SHA256 payment & webhook signature verification, replay-attack guard (`webhook_events`).
3. **IoT Device Controller** — Device registration, SHA-256 API keys, MQTT topics (`telemetry`, `commands`, `ack`, `status`), LWT offline detection, heartbeat tracking.
4. **Physical Delivery Verification** — `delivered_litres = (pulse_count / pulses_per_litre) * calibration_factor`, duplicate/stale/monotonicity rejection, strict hardware/simulation isolation.
5. **Intelligent Refund Engine** — Decimal math, `NOT_ELIGIBLE | ELIGIBLE | PENDING | PROCESSED | FAILED`, idempotent provider-confirmed refunds, failure alerts & retry counter.
6. **Fault Detection** — Severity-tiered engine (`CRITICAL` safe stop when online / honest offline mark, `HIGH` maintenance lock, `MEDIUM`/`LOW` monitoring), same-session deduplication, `OPEN → ACKNOWLEDGED → RESOLVED` with notes.
7. **Digital Service Receipt** — Persistent immutable receipts (`VERIFIED | PARTIAL | FAILED | UNVERIFIED | SIMULATED`), SHA-256 `integrity_hash`, ReportLab PDF, public privacy-safe `/verify/[receiptNumber]`.
8. **Operator Dashboard** — Industrial IoT command centre: KPIs, fleet cards, machine CRUD, remote commands, Live IoT WS view, paginated transactions, Recharts analytics, fault centre, payments/refunds, receipts & CSV exports.

## 6. Technology Stack
- **Frontend (`web/`):** Next.js 14 (App Router), TypeScript, Tailwind CSS, Three.js, React Three Fiber, Framer Motion, Recharts, Lucide React, `html5-qrcode`, `@supabase/supabase-js`.
- **Backend (`backend/`):** Python 3.12, FastAPI, SQLAlchemy 2.0, Pydantic v2, Alembic, `paho-mqtt`, `PyJWT`, `httpx`, `reportlab`, `qrcode`, `pytest`.
- **Database & Auth:** PostgreSQL / Supabase + RLS (`supabase/migrations/0001_proofvend_v2_schema.sql`), local SQLite fallback.
- **IoT & Simulation:** ESP32 Arduino C++ (`esp32_firmware/`), MQTT, Wokwi (`wokwi/`).
- **Deployment:** Vercel (`web/vercel.json`) & Render (`render.yaml`).

## 7. Database Design
Normalized UUID-PK schema (`backend/app/models_v2.py` + `models_webhook.py`, migrations `0001`–`0004`):
`v2_users`, `machines`, `v2_devices`, `v2_transactions`, `v2_payments`, `v2_refunds`, `sensor_telemetry` (unique `message_id`), `fault_events` (`status`, `stop_command_dispatched`, `resolution_notes`), `receipts` (`verification_status`, `integrity_hash`), `receipt_verifications`, `machine_commands`, `webhook_events`, `audit_logs`.

## 8. API Documentation
Interactive Swagger UI: `http://localhost:8000/docs`
- **System:** `GET /api/health`, `GET /api/analytics/overview`
- **Auth:** `POST /api/auth/register`, `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/session`, `GET|PATCH /api/auth/me`
- **Customer:** `GET /api/customer/dashboard`, `GET|POST /api/transactions`, `GET|PATCH /api/transactions/{id}`
- **QR & Machines:** `GET /api/machines`, `GET /api/machines/{id}`, `POST /api/machines`, `PATCH /api/machines/{id}`, `GET /api/machines/{id}/details`, `GET /api/v2/qr/verify/{token}`, `GET /api/v2/machines/{code}/qr.png`
- **Payments & Refunds:** `POST /api/payments/orders`, `POST /api/payments/orders/{id}/cancel`, `POST /api/payments/verify`, `POST /api/payments/webhook`, `GET /api/payments`, `GET /api/payments/{id}`, `POST /api/billing/finalize/{tx_id}`, `GET /api/refunds`, `GET /api/refunds/{id}`, `POST /api/refunds/{id}/process`, `GET /api/analytics/payments`
- **IoT & Telemetry:** `GET /api/devices`, `GET /api/devices/{id}`, `POST /api/devices/register`, `POST /api/devices/{id}/heartbeat`, `POST /api/devices/{id}/telemetry`, `GET /api/iot/status`, `POST /api/iot/activate/{tx_id}`, `POST /api/iot/transactions/{tx_id}/check-timeout`, `POST /api/iot/commands/{id}/ack`, `POST /api/iot/devices/{uid}/simulate-step`
- **Faults & Receipts:** `GET /api/phase7/faults`, `POST /api/phase7/faults/{id}/acknowledge`, `POST /api/phase7/faults/{id}/resolve`, `POST /api/receipts/generate/{tx_id}`, `GET /api/receipts`, `GET /api/receipts/{id}`, `GET /api/receipts/{id}/pdf`, `GET /api/receipts/verify/{receipt_number}` (public, zero PII)
- **Analytics & Exports:** `GET /api/analytics/revenue`, `GET /api/analytics/consumption`, `GET /api/analytics/machines`, `GET /api/exports/transactions.csv`, `GET /api/exports/analytics.csv`, `GET /api/exports/machines.csv`, `GET /api/exports/receipts.csv`
- **WebSocket:** `WS /ws/live`

## 9. MQTT Communication Architecture
- `proofvend/devices/{device_id}/telemetry` (device → backend)
- `proofvend/devices/{device_id}/commands` (backend → device)
- `proofvend/devices/{device_id}/ack` (device → backend)
- `proofvend/devices/{device_id}/status` (heartbeat + LWT offline)

## 10. Physical Hardware Requirements
- ESP32 DevKit + Hall-effect water flow sensor (with 5V→3.3V divider if 5V output).
- Rated external MOSFET/relay driver module with flyback diode + dedicated pump power supply (**NEVER drive a pump directly from ESP32 GPIO**).
- Calibrated measuring container (1 L / 2 L) to measure actual `pulses_per_litre`.

## 11. Payment & Refund Workflow
Order created server-side → Razorpay Test checkout → HMAC-SHA256 verification (or replay-safe webhook) → payment-authorized MQTT activation → verified sensor delivery → Decimal billing (`actual_charge = min(delivered * price, paid)`, `refund_due = paid - actual_charge`) → idempotent provider-confirmed refund.

## 12. Fault Detection Workflow
Every telemetry packet & heartbeat evaluates thresholds → deduplicates open/acknowledged incidents → `CRITICAL` triggers safe stop if device is `ONLINE` (honestly marks `stop_command_dispatched=False` if offline) → operator reviews, acknowledges, and resolves with required notes.

## 13. Digital Service Receipt Workflow
Finalized transactions generate immutable `Receipt` records with SHA-256 `integrity_hash`. Simulation telemetry strictly yields `SIMULATED` (never `VERIFIED`). Public verification (`/verify/[receiptNumber]`) hides all customer PII and logs `ReceiptVerification`.

## 14. Installation Instructions
See root `README.md`.

## 15. Deployment Instructions
See `docs/DEPLOYMENT_GUIDE.md`.

## 16. Testing Report
28 automated backend pytest tests covering Phases 1–8 (`test_phase8_e2e.py`, `test_phase7.py`, `test_phase6.py`, `test_phase5.py`, `test_phase4.py`, `test_phase3.py`, `test_phase2.py`, `test_v2_api.py`) + full Next.js production build (`27` routes).

## 17. Known Limitations
- Live cloud credentials (Supabase, Razorpay Test Mode, HiveMQ MQTT TLS) are not configured locally.
- Physical ESP32 + flow-sensor bench calibration has not been performed yet.
- `next@14.2.21` has a published advisory; upgrade before public production launch.
- Legacy Phase 1 `/api/v2/receipts/*` routes remain unauthenticated for backward compatibility — disable/restrict them before public production deployment.

## 18. Future Enhancements
- Live Razorpay Checkout.js modal integration, WhatsApp/SMS receipt notifications, anomaly ML model for drift detection, multi-tenant operator organizations, automated Alembic CD pipeline, and production TLS CA pinning on ESP32.
