-- ProofVend 2.0 Canonical PostgreSQL / Supabase Migration
-- Follows Supabase Postgres Best Practices:
--   * UUID primary keys
--   * timestamptz everywhere
--   * numeric(12,2) for INR currency, numeric(10,3) for litres
--   * Explicit CHECK constraints & FK indexes
--   * RLS enabled on ALL exposed public tables
--   * Role checks use app_metadata (NEVER user_metadata!)
--   * Policies use `TO authenticated` / `TO anon` (never deprecated auth.role())

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 1. USERS
CREATE TABLE IF NOT EXISTS public.users (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  supabase_uid uuid UNIQUE REFERENCES auth.users(id) ON DELETE SET NULL,
  email text NOT NULL UNIQUE,
  full_name text NOT NULL,
  phone text,
  role text NOT NULL DEFAULT 'CUSTOMER' CHECK (role IN ('CUSTOMER','OPERATOR','ADMIN')),
  is_active boolean NOT NULL DEFAULT true,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- 2. MACHINES
CREATE TABLE IF NOT EXISTS public.machines (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  machine_code text NOT NULL UNIQUE,
  name text NOT NULL,
  location text NOT NULL,
  qr_token text NOT NULL UNIQUE,
  operating_mode text NOT NULL DEFAULT 'SIMULATION' CHECK (operating_mode IN ('SIMULATION','HARDWARE')),
  status text NOT NULL DEFAULT 'AVAILABLE' CHECK (status IN ('AVAILABLE','DISPENSING','OFFLINE','MAINTENANCE','DISABLED','FAULT_LOCKED')),
  is_enabled boolean NOT NULL DEFAULT true,
  price_per_litre numeric(10,2) NOT NULL DEFAULT 2.00 CHECK (price_per_litre > 0),
  tank_capacity_litres numeric(10,2) NOT NULL DEFAULT 500.00 CHECK (tank_capacity_litres > 0),
  tank_level_litres numeric(10,2) NOT NULL DEFAULT 0.00 CHECK (tank_level_litres >= 0),
  pulses_per_litre integer NOT NULL DEFAULT 450 CHECK (pulses_per_litre > 0),
  calibration_factor numeric(8,4) NOT NULL DEFAULT 1.0000 CHECK (calibration_factor > 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- 3. DEVICES
CREATE TABLE IF NOT EXISTS public.devices (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  machine_id uuid NOT NULL UNIQUE REFERENCES public.machines(id) ON DELETE CASCADE,
  device_uid text NOT NULL UNIQUE,
  hardware_model text NOT NULL DEFAULT 'ESP32-WROOM-32',
  firmware_version text NOT NULL DEFAULT 'v2.0.0-mqtt',
  mqtt_client_id text UNIQUE,
  connection_status text NOT NULL DEFAULT 'OFFLINE' CHECK (connection_status IN ('ONLINE','OFFLINE','DEGRADED','FAULT')),
  sensor_status text NOT NULL DEFAULT 'DISCONNECTED',
  pump_status text NOT NULL DEFAULT 'IDLE' CHECK (pump_status IN ('IDLE','RUNNING','FAULT','SAFE_SHUTDOWN')),
  hardware_verified boolean NOT NULL DEFAULT false,
  current_flow_rate numeric(10,3) NOT NULL DEFAULT 0.000 CHECK (current_flow_rate >= 0),
  last_pulse_count integer NOT NULL DEFAULT 0 CHECK (last_pulse_count >= 0),
  last_heartbeat_at timestamptz,
  rssi_dbm integer,
  api_key_hash text NOT NULL,
  is_simulated boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- 4. TRANSACTIONS
CREATE TABLE IF NOT EXISTS public.transactions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  reference_code text NOT NULL UNIQUE,
  user_id uuid REFERENCES public.users(id) ON DELETE SET NULL,
  machine_id uuid NOT NULL REFERENCES public.machines(id) ON DELETE RESTRICT,
  device_id uuid REFERENCES public.devices(id) ON DELETE SET NULL,
  status text NOT NULL DEFAULT 'CREATED' CHECK (status IN ('CREATED','PAYMENT_PENDING','PAID','DISPENSING','COMPLETED','FAILED','CANCELLED','FAULT_STOPPED')),
  mode text NOT NULL DEFAULT 'SIMULATION' CHECK (mode IN ('SIMULATION','HARDWARE')),
  is_simulated boolean NOT NULL DEFAULT false,
  requested_litres numeric(10,3) NOT NULL CHECK (requested_litres > 0),
  delivered_litres numeric(10,3) NOT NULL DEFAULT 0.000 CHECK (delivered_litres >= 0),
  price_per_litre numeric(10,2) NOT NULL CHECK (price_per_litre > 0),
  estimated_amount numeric(12,2) NOT NULL CHECK (estimated_amount >= 0),
  amount_paid numeric(12,2) NOT NULL DEFAULT 0.00 CHECK (amount_paid >= 0),
  actual_charge numeric(12,2) NOT NULL DEFAULT 0.00 CHECK (actual_charge >= 0),
  refund_due numeric(12,2) NOT NULL DEFAULT 0.00 CHECK (refund_due >= 0),
  refund_processed numeric(12,2) NOT NULL DEFAULT 0.00 CHECK (refund_processed >= 0),
  sensor_verified boolean NOT NULL DEFAULT false,
  valid_telemetry_count integer NOT NULL DEFAULT 0,
  final_pulse_count integer NOT NULL DEFAULT 0,
  avg_flow_rate numeric(10,3) NOT NULL DEFAULT 0.000,
  completion_reason text,
  created_at timestamptz NOT NULL DEFAULT now(),
  paid_at timestamptz,
  started_at timestamptz,
  completed_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now(),
  CONSTRAINT ck_tx_charge_cap CHECK (actual_charge <= amount_paid OR amount_paid = 0)
);
CREATE INDEX IF NOT EXISTS idx_tx_user_id ON public.transactions(user_id);
CREATE INDEX IF NOT EXISTS idx_tx_machine_status ON public.transactions(machine_id, status);

-- 5. PAYMENTS
CREATE TABLE IF NOT EXISTS public.payments (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  transaction_id uuid NOT NULL UNIQUE REFERENCES public.transactions(id) ON DELETE CASCADE,
  provider text NOT NULL DEFAULT 'RAZORPAY_TEST',
  gateway_order_id text NOT NULL UNIQUE,
  gateway_payment_id text UNIQUE,
  signature_verified boolean NOT NULL DEFAULT false,
  webhook_verified boolean NOT NULL DEFAULT false,
  amount numeric(12,2) NOT NULL CHECK (amount >= 0),
  currency text NOT NULL DEFAULT 'INR',
  status text NOT NULL DEFAULT 'ORDER_CREATED',
  idempotency_key text NOT NULL UNIQUE,
  failure_reason text,
  is_demo boolean NOT NULL DEFAULT false,
  raw_metadata jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);

-- 6. REFUNDS
CREATE TABLE IF NOT EXISTS public.refunds (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  transaction_id uuid NOT NULL UNIQUE REFERENCES public.transactions(id) ON DELETE CASCADE,
  payment_id uuid REFERENCES public.payments(id) ON DELETE SET NULL,
  idempotency_key text NOT NULL UNIQUE,
  refund_type text NOT NULL DEFAULT 'PARTIAL' CHECK (refund_type IN ('FULL','PARTIAL','NONE')),
  amount_due numeric(12,2) NOT NULL CHECK (amount_due >= 0),
  amount_processed numeric(12,2) NOT NULL DEFAULT 0.00 CHECK (amount_processed >= 0),
  status text NOT NULL DEFAULT 'DUE',
  gateway_refund_id text UNIQUE,
  reason text NOT NULL,
  is_demo boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(),
  processed_at timestamptz,
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_refunds_status ON public.refunds(status);

-- 7. SENSOR TELEMETRY
CREATE TABLE IF NOT EXISTS public.sensor_telemetry (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  machine_id uuid NOT NULL REFERENCES public.machines(id) ON DELETE CASCADE,
  device_id uuid REFERENCES public.devices(id) ON DELETE SET NULL,
  transaction_id uuid REFERENCES public.transactions(id) ON DELETE SET NULL,
  delivered_litres numeric(10,3) NOT NULL CHECK (delivered_litres >= 0),
  flow_rate_lpm numeric(10,3) NOT NULL CHECK (flow_rate_lpm >= 0),
  pulse_count integer NOT NULL CHECK (pulse_count >= 0),
  pump_status text NOT NULL,
  sensor_status text NOT NULL,
  is_anomaly boolean NOT NULL DEFAULT false,
  is_simulated boolean NOT NULL DEFAULT false,
  source text NOT NULL,
  recorded_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_tel_tx_time ON public.sensor_telemetry(transaction_id, recorded_at DESC);
CREATE INDEX IF NOT EXISTS idx_tel_machine_time ON public.sensor_telemetry(machine_id, recorded_at DESC);

-- 8. FAULT EVENTS
CREATE TABLE IF NOT EXISTS public.fault_events (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  machine_id uuid NOT NULL REFERENCES public.machines(id) ON DELETE CASCADE,
  device_id uuid REFERENCES public.devices(id) ON DELETE SET NULL,
  transaction_id uuid REFERENCES public.transactions(id) ON DELETE SET NULL,
  fault_code text NOT NULL,
  severity text NOT NULL CHECK (severity IN ('LOW','MEDIUM','HIGH','CRITICAL')),
  message text NOT NULL,
  safe_shutdown_triggered boolean NOT NULL DEFAULT false,
  is_resolved boolean NOT NULL DEFAULT false,
  is_simulated boolean NOT NULL DEFAULT false,
  metadata_json jsonb,
  created_at timestamptz NOT NULL DEFAULT now(),
  resolved_at timestamptz,
  resolved_by text
);
CREATE INDEX IF NOT EXISTS idx_faults_open ON public.fault_events(machine_id, is_resolved);

-- 9. RECEIPTS
CREATE TABLE IF NOT EXISTS public.receipts (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  receipt_number text NOT NULL UNIQUE,
  transaction_id uuid NOT NULL UNIQUE REFERENCES public.transactions(id) ON DELETE CASCADE,
  machine_code text NOT NULL,
  customer_email text,
  requested_litres numeric(10,3) NOT NULL,
  delivered_litres numeric(10,3) NOT NULL,
  amount_paid numeric(12,2) NOT NULL,
  actual_charge numeric(12,2) NOT NULL,
  refund_amount numeric(12,2) NOT NULL,
  sensor_verified boolean NOT NULL DEFAULT false,
  sensor_source text NOT NULL,
  fault_summary text,
  refund_status text NOT NULL,
  issued_at timestamptz NOT NULL DEFAULT now()
);

-- 10. MACHINE COMMANDS
CREATE TABLE IF NOT EXISTS public.machine_commands (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  machine_id uuid NOT NULL REFERENCES public.machines(id) ON DELETE CASCADE,
  device_id uuid REFERENCES public.devices(id) ON DELETE SET NULL,
  transaction_id uuid REFERENCES public.transactions(id) ON DELETE SET NULL,
  command_type text NOT NULL,
  payload jsonb,
  status text NOT NULL DEFAULT 'PENDING',
  issued_by text NOT NULL,
  ack_message text,
  created_at timestamptz NOT NULL DEFAULT now(),
  published_at timestamptz,
  acknowledged_at timestamptz
);
CREATE INDEX IF NOT EXISTS idx_cmd_machine_status ON public.machine_commands(machine_id, status);

-- 11. AUDIT LOGS
CREATE TABLE IF NOT EXISTS public.audit_logs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  actor text NOT NULL,
  actor_role text NOT NULL,
  action text NOT NULL,
  entity_type text NOT NULL,
  entity_id text NOT NULL,
  details jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);

-- ENABLE RLS ON ALL PUBLIC TABLES
ALTER TABLE public.users ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.machines ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.devices ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.transactions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.payments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.refunds ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.sensor_telemetry ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.fault_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.receipts ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.machine_commands ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;

-- Public read access for enabled machines (QR lookup)
CREATE POLICY "machines_public_read" ON public.machines
  FOR SELECT TO anon, authenticated USING (is_enabled = true);

-- Customers can read only their own profile & transactions
CREATE POLICY "users_self_select" ON public.users
  FOR SELECT TO authenticated USING ((select auth.uid()) = supabase_uid);

CREATE POLICY "tx_owner_select" ON public.transactions
  FOR SELECT TO authenticated
  USING (user_id IN (SELECT id FROM public.users WHERE supabase_uid = (select auth.uid())));

-- Operators / Admins read & manage all via app_metadata.role (NEVER user_metadata!)
CREATE POLICY "machines_operator_all" ON public.machines
  FOR ALL TO authenticated
  USING ((auth.jwt() -> 'app_metadata' ->> 'role') IN ('OPERATOR','ADMIN'))
  WITH CHECK ((auth.jwt() -> 'app_metadata' ->> 'role') IN ('OPERATOR','ADMIN'));

CREATE POLICY "faults_operator_select" ON public.fault_events
  FOR SELECT TO authenticated
  USING ((auth.jwt() -> 'app_metadata' ->> 'role') IN ('OPERATOR','ADMIN'));

CREATE POLICY "audit_operator_select" ON public.audit_logs
  FOR SELECT TO authenticated
  USING ((auth.jwt() -> 'app_metadata' ->> 'role') IN ('OPERATOR','ADMIN'));
