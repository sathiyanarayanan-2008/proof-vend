# ProofVend 2.0 — Hackathon Demo Guide & Fallback Playbook

> **Rule #1:** Always clearly tell judges which steps are running in **SIMULATION MODE** vs **PHYSICAL ESP32 HARDWARE MODE** and **DEMO / TEST PAYMENT MODE**. Never claim simulated readings are real sensor measurements.

## Pre-Demo Checklist
- [ ] Backend running: `cd backend && .\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000`
- [ ] Health green: open `http://localhost:8000/api/health` (`database.connected: true`)
- [ ] Frontend running: `cd web && npm.cmd run dev` (or `npm.cmd run start` after `npm.cmd run build`)
- [ ] Open browser tabs ready: `/`, `/scan`, `/machines/PV-M01`, `/operator`, `/operator/iot`, `/operator/faults`, `/operator/receipts`
- [ ] Run pytest once before presenting as live proof of backend invariants

## 5-Minute Live Demo Script
1. **Landing Page (`/`)**: Rotate the interactive 3D water dispenser; pitch tagline *"Pay Only For What You Actually Receive."*
2. **Smart QR Access (`/scan`)**:
   - Paste `BAD-TOKEN-999` → show instant backend `404` rejection.
   - Paste `QR-PV-HW01-ESP32` → show honest `OFFLINE` hardware warning.
   - Paste `QR-PV-M01-SIM` → show `Verified — Ready` → open machine details.
3. **Quantity & Transparent Pricing (`/machines/PV-M01`)**: Toggle 1L / 2L / 5L / Custom, review Terms of Service, confirm order (`POST /api/transactions`).
4. **Operator Command Centre (`/operator`)**: Show live KPIs, fleet cards, WebSocket badge, and Revenue/Consumption analytics (`/operator/analytics`).
5. **Live IoT & Simulation Mode (`/operator/iot`)**: Point out `PV-HW01` honestly `OFFLINE` (zero fake readings) vs `PV-M01` explicitly labeled `SIMULATION`. Show MQTT topic map and safety limits.
6. **Fault Detection (`/operator/faults`)**: Demonstrate `OPEN → ACKNOWLEDGED → RESOLVED` with required resolution notes.
7. **Digital Service Receipt & Public Verify (`/operator/receipts` → `/verify/[receiptNumber]`)**: Show SHA-256 integrity hash check, explicit `SIMULATED` badge (never falsely marked physically `VERIFIED`), zero exposed PII, and downloadable CSV/PDF.
8. **Automated Test Proof**: Show the terminal output of all 8 passing pytest suites (`test_phase8_e2e.py` proving full, partial, and interrupted fault journeys).

## Fallback Procedures
- **No ESP32 Hardware on Demo Day:** Use `PV-M01` (`SIMULATION MODE`) explicitly labeled on screen and show `esp32_firmware/proofvend_esp32/proofvend_esp32.ino` + `wokwi/` sketch.
- **No MQTT Broker / Spotty Wi-Fi:** Backend runs cleanly with `MQTT_ENABLED=false` using local SQLite + HTTP + WebSockets.
- **No Live Razorpay/Supabase Keys:** Run Swagger (`/docs`) or pytest E2E tests showing real HMAC-SHA256 verification and `503` honest guardrails instead of fake confirmations.
