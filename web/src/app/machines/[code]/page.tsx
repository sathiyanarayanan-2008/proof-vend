"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Droplets,
  Loader2,
  MapPin,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { apiFetch, formatINR } from "@/lib/api";

const Dispenser3D = dynamic(
  () => import("@/components/Dispenser3D").then((m) => m.Dispenser3D),
  { ssr: false, loading: () => <div className="glass h-[360px] animate-pulse" /> }
);

const PRESET_LITRES = [1, 2, 5];

export default function MachineDetailAndPurchasePage() {
  const params = useParams<{ code: string }>();
  const code = params?.code || "";
  const { token } = useAuth();

  const [machine, setMachine] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Module 5: Quantity Selection
  const [mode, setMode] = useState<"preset" | "custom">("preset");
  const [selectedLitres, setSelectedLitres] = useState<number>(2);
  const [customInput, setCustomInput] = useState<string>("3.5");

  // Module 6: Purchase Confirmation (creates CREATED tx ONLY — NO fake payment, NO pump start!)
  const [showConfirm, setShowConfirm] = useState(false);
  const [acceptedTos, setAcceptedTos] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [createdTx, setCreatedTx] = useState<any | null>(null);

  useEffect(() => {
    if (!code) return;
    setLoading(true);
    apiFetch(`/api/machines/${encodeURIComponent(code)}`)
      .then(setMachine)
      .catch((e) => setLoadError(e.message))
      .finally(() => setLoading(false));
  }, [code]);

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Loading machine details from backend…
      </div>
    );
  }

  if (loadError || !machine) {
    return (
      <div className="mx-auto max-w-lg py-12">
        <div className="glass space-y-3 border-rose-400/35 p-8 text-center">
          <AlertTriangle className="mx-auto h-10 w-10 text-rose-300" />
          <h1 className="font-display text-xl font-bold text-white">Machine Not Found</h1>
          <p className="text-xs text-slate-400">{loadError}</p>
          <Link href="/scan" className="btn-secondary mt-2">
            Back to QR Scanner
          </Link>
        </div>
      </div>
    );
  }

  const capacity = Number(machine.tank_capacity_litres) || 0;
  const level = Number(machine.tank_level_litres) || 0;
  const pct = capacity > 0 ? Math.min(100, (level / capacity) * 100) : 0;
  const pricePerLitre = Number(machine.price_per_litre) || 2;
  const effectiveQty = mode === "custom" ? Number(customInput) : selectedLitres;
  const qtyValid =
    Number.isFinite(effectiveQty) && effectiveQty > 0 && effectiveQty <= capacity;
  const estimatedTotal = qtyValid ? effectiveQty * pricePerLitre : 0;
  const isAvailable = machine.is_enabled && machine.status === "AVAILABLE";
  const isOnline = machine.device?.connection_status === "ONLINE";

  async function handleConfirmPurchase() {
    if (!qtyValid || !acceptedTos) return;
    setSubmitting(true);
    setActionError(null);
    try {
      const tx = await apiFetch("/api/transactions", {
        method: "POST",
        token,
        body: JSON.stringify({
          machine_id: machine.id,
          requested_litres: effectiveQty,
        }),
      });
      setCreatedTx(tx);
      setShowConfirm(false);
    } catch (err: any) {
      setActionError(err.message);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="space-y-8">
      <div className="grid gap-8 lg:grid-cols-12">
        {/* Left: 3D Machine Visualization */}
        <div className="space-y-4 lg:col-span-5">
          <Dispenser3D
            tankPercent={pct}
            flowRate={Number(machine.device?.current_flow_rate || 0)}
            isFault={machine.status === "FAULT_LOCKED"}
            isHardware={machine.operating_mode === "HARDWARE"}
            height={380}
          />
          <div className="glass grid grid-cols-3 gap-2 p-4 text-center text-xs">
            <div>
              <div className="text-slate-400">Availability</div>
              <div
                className={`mt-1 font-mono font-semibold ${
                  isAvailable ? "text-emerald-300" : "text-amber-300"
                }`}
              >
                {machine.status}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Connection</div>
              <div className="mt-1 inline-flex items-center gap-1 font-mono font-semibold text-white">
                {isOnline ? (
                  <Wifi className="h-3 w-3 text-emerald-300" />
                ) : (
                  <WifiOff className="h-3 w-3 text-rose-300" />
                )}
                {machine.device?.connection_status || "NONE"}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Tank</div>
              <div className="mt-1 font-mono font-semibold text-cyan-300">
                {level.toFixed(0)}/{capacity.toFixed(0)} L
              </div>
            </div>
          </div>
        </div>

        {/* Right: Module 4 (Details) + Module 5 (Quantity) + Module 6 (Confirmation) */}
        <div className="space-y-5 lg:col-span-7">
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-xs text-cyan-300">{machine.machine_code}</span>
              <span className="rounded-full bg-white/10 px-2.5 py-0.5 font-mono text-[10px] text-slate-200">
                {machine.operating_mode}
              </span>
            </div>
            <h1 className="font-display text-3xl font-bold text-white">{machine.name}</h1>
            <p className="inline-flex items-center gap-1.5 text-sm text-slate-400">
              <MapPin className="h-4 w-4 text-cyan-300" /> {machine.location}
            </p>
          </div>

          {/* Machine Specs Card */}
          <div className="glass grid grid-cols-2 gap-3 p-4 text-xs sm:grid-cols-4">
            <div>
              <div className="text-slate-400">Service</div>
              <div className="mt-0.5 font-semibold text-white">Purified Water</div>
            </div>
            <div>
              <div className="text-slate-400">Price / Litre</div>
              <div className="mt-0.5 font-mono font-semibold text-cyan-300">
                {formatINR(pricePerLitre)}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Health</div>
              <div className="mt-0.5 font-semibold text-emerald-300">
                {machine.device?.sensor_status || "UNLINKED"}
              </div>
            </div>
            <div>
              <div className="text-slate-400">Machine ID</div>
              <div className="mt-0.5 truncate font-mono text-[11px] text-slate-300">
                {machine.id.slice(0, 8)}…
              </div>
            </div>
          </div>

          {!isAvailable && (
            <div className="flex items-start gap-2 rounded-xl border border-amber-400/40 bg-amber-500/10 p-4 text-xs text-amber-100">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
              <span>
                This machine is currently <strong>{machine.status}</strong> and cannot accept new purchase orders.
                Please scan an available unit.
              </span>
            </div>
          )}

          {/* Created Transaction Success Card (No fake payment / no pump activation!) */}
          {createdTx ? (
            <div className="glass space-y-4 border-emerald-400/40 p-6">
              <div className="flex items-center gap-2 text-emerald-300">
                <CheckCircle2 className="h-5 w-5" />
                <h2 className="font-display text-lg font-bold text-white">
                  Purchase Order Created ({createdTx.status})
                </h2>
              </div>
              <p className="text-xs leading-relaxed text-slate-300">
                Transaction <code className="font-mono text-cyan-200">{createdTx.reference_code}</code>{" "}
                has been saved in the backend for{" "}
                <strong>{createdTx.requested_litres} L</strong> at an estimated{" "}
                <strong>{formatINR(createdTx.estimated_amount)}</strong>. Payment capture
                and physical pump activation are intentionally deferred to the next phase — no
                money was charged and no pump was started.
              </p>
              <div className="flex flex-wrap gap-3">
                <Link href="/history" className="btn-primary text-xs">
                  View Transaction History
                </Link>
                <button onClick={() => setCreatedTx(null)} className="btn-secondary text-xs">
                  Create Another Order
                </button>
              </div>
            </div>
          ) : (
            <div className="glass space-y-5 p-6">
              <div className="flex items-center justify-between">
                <h2 className="font-display text-lg font-semibold text-white">
                  Select Water Quantity
                </h2>
                <span className="font-mono text-xs text-cyan-300">
                  Max capacity: {capacity.toFixed(1)} L
                </span>
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {PRESET_LITRES.map((v) => {
                  const active = mode === "preset" && selectedLitres === v;
                  return (
                    <button
                      key={v}
                      type="button"
                      onClick={() => {
                        setMode("preset");
                        setSelectedLitres(v);
                      }}
                      className={`rounded-xl border p-4 text-left transition ${
                        active
                          ? "border-cyan-300 bg-cyan-400/15 shadow-[0_0_20px_-6px_rgba(34,211,238,0.5)]"
                          : "border-white/10 bg-slate-950/60 hover:border-cyan-400/40"
                      }`}
                    >
                      <div className="font-display text-2xl font-bold text-white">{v} L</div>
                      <div className="mt-1 font-mono text-xs text-cyan-300">
                        {formatINR(v * pricePerLitre)}
                      </div>
                    </button>
                  );
                })}
                <button
                  type="button"
                  onClick={() => setMode("custom")}
                  className={`rounded-xl border p-4 text-left transition ${
                    mode === "custom"
                      ? "border-violet-400 bg-violet-500/15"
                      : "border-white/10 bg-slate-950/60 hover:border-violet-400/40"
                  }`}
                >
                  <div className="font-display text-lg font-bold text-white">Custom</div>
                  <div className="mt-1 text-xs text-violet-300">Enter litres</div>
                </button>
              </div>

              {mode === "custom" && (
                <div>
                  <label className="text-xs font-medium text-slate-300">
                    Custom Quantity (0.1 – {capacity.toFixed(1)} L)
                  </label>
                  <input
                    type="number"
                    min={0.1}
                    max={capacity}
                    step={0.1}
                    value={customInput}
                    onChange={(e) => setCustomInput(e.target.value)}
                    className="input-field mt-1 font-mono text-base"
                  />
                </div>
              )}

              {!qtyValid && (
                <div className="rounded-xl border border-rose-400/35 bg-rose-500/10 p-3 text-xs text-rose-200">
                  Quantity must be greater than 0 and must not exceed machine capacity ({capacity.toFixed(1)} L).
                </div>
              )}

              <div className="flex items-baseline justify-between border-t border-white/10 pt-4">
                <div>
                  <div className="text-xs text-slate-400">Dynamic Estimated Total</div>
                  <div className="text-[11px] text-slate-500">
                    {qtyValid ? `${effectiveQty} L × ${formatINR(pricePerLitre)}/L` : "Enter valid quantity"}
                  </div>
                </div>
                <div className="font-display text-3xl font-bold text-cyan-300 tabular-nums">
                  {formatINR(estimatedTotal)}
                </div>
              </div>

              {actionError && (
                <div className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-200">
                  {actionError}
                </div>
              )}

              {!showConfirm ? (
                <button
                  type="button"
                  disabled={!isAvailable || !qtyValid}
                  onClick={() => setShowConfirm(true)}
                  className="btn-primary w-full py-3"
                >
                  <Droplets className="h-4 w-4" />
                  Review Purchase Confirmation
                </button>
              ) : (
                <div className="space-y-4 rounded-xl border border-cyan-400/30 bg-slate-950/70 p-4">
                  <div className="flex items-center gap-2 text-sm font-semibold text-white">
                    <ShieldCheck className="h-4 w-4 text-cyan-300" />
                    Confirm Purchase Details
                  </div>
                  <div className="grid grid-cols-2 gap-2 text-xs text-slate-300">
                    <span>Machine:</span>
                    <span className="text-right font-mono text-white">{machine.machine_code}</span>
                    <span>Selected Quantity:</span>
                    <span className="text-right font-mono text-white">{effectiveQty} L</span>
                    <span>Price / Litre:</span>
                    <span className="text-right font-mono text-white">{formatINR(pricePerLitre)}</span>
                    <span>Estimated Total:</span>
                    <span className="text-right font-mono font-semibold text-cyan-300">
                      {formatINR(estimatedTotal)}
                    </span>
                  </div>
                  <label className="flex cursor-pointer items-start gap-2 text-[11px] text-slate-300">
                    <input
                      type="checkbox"
                      checked={acceptedTos}
                      onChange={(e) => setAcceptedTos(e.target.checked)}
                      className="mt-0.5 rounded border-white/25 bg-slate-950 text-cyan-400"
                    />
                    <span>
                      I agree to the ProofVend Terms of Service. I understand this step only creates a
                      backend transaction record — payment and physical dispensing happen in later phases.
                    </span>
                  </label>
                  <div className="flex gap-2.5">
                    <button
                      type="button"
                      onClick={() => setShowConfirm(false)}
                      className="btn-secondary flex-1 text-xs"
                    >
                      Edit
                    </button>
                    <button
                      type="button"
                      disabled={!acceptedTos || submitting}
                      onClick={handleConfirmPurchase}
                      className="btn-primary flex-1 text-xs"
                    >
                      {submitting ? <Loader2 className="h-4 w-4 animate-spin" /> : null}
                      Confirm Purchase
                    </button>
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
