# ProofVend 2.0 — Deployment Guide (Vercel + Render + Supabase + MQTT + ESP32)

## 1. Database & Auth (Supabase)
1. Create a Supabase project.
2. Open **SQL Editor** and run `supabase/migrations/0001_proofvend_v2_schema.sql`.
3. Assign operator role in Supabase Dashboard → Auth → Users → **`app_metadata`** (NEVER `user_metadata`): `{"role": "ADMIN"}`.
4. Note your `DATABASE_URL` (PostgreSQL URI with `?sslmode=require`), `SUPABASE_URL`, `SUPABASE_ANON_KEY`, and `SUPABASE_JWT_SECRET`.

## 2. Backend Deployment (Render)
1. Push repository to GitHub (confirm `.gitignore` excluded `.env`, `.env.local`, `*.db`, `config.h`).
2. Create a Blueprint on Render using `render.yaml` (`rootDir: backend`).
3. Set required env vars:
   - `ENVIRONMENT=production`
   - `AUTH_DEV_MODE=false`
   - `DATABASE_URL=<supabase postgres uri>`
   - `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_JWT_SECRET`
   - `RAZORPAY_KEY_ID` (Test Mode `rzp_test_...`), `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET`
   - `CORS_ORIGINS=https://your-app.vercel.app`
   - `PUBLIC_WEB_URL=https://your-app.vercel.app`
   - `MQTT_ENABLED=true`, `MQTT_BROKER_HOST`, `MQTT_BROKER_PORT=8883`, `MQTT_USE_TLS=true`, `MQTT_USERNAME`, `MQTT_PASSWORD`
4. Run migrations after first deploy: `alembic upgrade head`.
5. Note: Disable/restrict legacy unauthenticated `/api/v2/receipts/*` routes before public production launch.

## 3. Frontend Deployment (Vercel)
1. Import repository in Vercel with **Root Directory: `web`**.
2. Upgrade `next` to a patched release before public deployment.
3. Configure env vars (NO secrets in `NEXT_PUBLIC_*`!):
   - `NEXT_PUBLIC_API_URL=https://your-render-backend.onrender.com`
   - `NEXT_PUBLIC_WS_URL=wss://your-render-backend.onrender.com/ws/live`
   - `NEXT_PUBLIC_SUPABASE_URL`
   - `NEXT_PUBLIC_SUPABASE_ANON_KEY`
4. Deploy. Verify `/api/health` and `/scan` camera access (HTTPS required for mobile camera).

## 4. Razorpay Test Mode Webhook
Point Razorpay Test Mode Webhook to `https://your-render-backend.onrender.com/api/payments/webhook` with secret `RAZORPAY_WEBHOOK_SECRET` and events: `payment.captured`, `payment.failed`, `refund.processed`, `refund.failed`.

## 5. MQTT Broker & ESP32
Follow `esp32_firmware/README.md`. Pin your broker root CA certificate via `setCACert()` before production TLS use.
