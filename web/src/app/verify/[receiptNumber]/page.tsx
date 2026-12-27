"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, ShieldCheck, ShieldX } from "lucide-react";
import { apiFetch, formatINR } from "@/lib/api";

export default function PublicVerifyReceiptPage() {
  const params = useParams<{ receiptNumber: string }>();
  const receiptNumber = params?.receiptNumber || "";
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!receiptNumber) return;
    apiFetch(`/api/receipts/verify/${encodeURIComponent(receiptNumber)}`)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [receiptNumber]);

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Verifying receipt integrity…
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="mx-auto max-w-lg py-12">
        <div className="glass space-y-3 border-rose-400/40 p-8 text-center">
          <ShieldX className="mx-auto h-12 w-12 text-rose-300" />
          <h1 className="font-display text-2xl font-bold text-white">Receipt Not Found</h1>
          <p className="text-xs text-slate-400">{error || "Invalid receipt number."}</p>
          <Link href="/" className="btn-secondary mt-2 text-xs">
            Return Home
          </Link>
        </div>
      </div>
    );
  }

  const isPhysVerified = data.physically_verified;
  const isSim = data.is_simulated;

  return (
    <div className="mx-auto max-w-2xl space-y-6 py-6">
      <div className="text-center">
        <p className="font-mono text-xs uppercase tracking-[0.22em] text-cyan-300">
          Public Privacy-Safe Verification
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">
          {data.receipt_number}
        </h1>
      </div>

      <div
        className={`glass space-y-5 p-6 ${
          isPhysVerified
            ? "border-emerald-400/40"
            : isSim
            ? "border-amber-400/40"
            : "border-rose-400/35"
        }`}
      >
        <div className="flex items-center justify-center gap-2.5 text-center">
          {isPhysVerified ? (
            <ShieldCheck className="h-7 w-7 text-emerald-300" />
          ) : isSim ? (
            <AlertTriangle className="h-7 w-7 text-amber-300" />
          ) : (
            <CheckCircle2 className="h-7 w-7 text-cyan-300" />
          )}
          <span className="font-display text-xl font-bold text-white">
            Status: {data.verification_status}
          </span>
        </div>

        {isSim && (
          <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-center text-xs text-amber-100">
            This receipt came from <strong>SIMULATION MODE</strong> and is NOT proof of physical water delivery.
          </div>
        )}

        <div className="grid gap-3 text-xs sm:grid-cols-2">
          {[
            ["Integrity Hash Valid", data.integrity_hash_valid ? "YES (SHA-256 Match)" : "NO"],
            ["Payment Verified", data.payment_verified ? "YES" : "NO"],
            ["Sensor Source", data.sensor_source],
            ["Machine Code", data.machine_code],
            ["Requested Quantity", `${data.requested_litres} L`],
            ["Delivered Quantity", `${data.delivered_litres} L`],
            ["Final Charge", formatINR(data.actual_charge)],
            ["Refund Amount", `${formatINR(data.refund_amount)} (${data.refund_status})`],
            ["Faults Recorded", data.has_faults ? "YES" : "None"],
            ["Issued At", new Date(data.issued_at).toLocaleString()],
          ].map(([k, v]) => (
            <div key={k} className="rounded-xl border border-white/[0.07] bg-slate-950/60 p-3">
              <div className="text-[10px] uppercase tracking-wider text-slate-400">{k}</div>
              <div className="mt-1 font-mono font-semibold text-white">{v}</div>
            </div>
          ))}
        </div>

        <p className="text-center text-[11px] text-slate-500">
          Privacy Guarantee: No customer email, phone, user ID, or payment credentials are exposed on this public verification page.
        </p>
      </div>
    </div>
  );
}
