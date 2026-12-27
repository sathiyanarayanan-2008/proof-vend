"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { FileCheck2, Loader2, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch, formatINR } from "@/lib/api";

function CustomerReceiptsContent() {
  const { token } = useAuth();
  const [receipts, setReceipts] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    apiFetch<any[]>("/api/receipts", { token })
      .then(setReceipts)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return (
      <div className="flex min-h-[45vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Loading your digital receipts…
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
          Customer Digital Receipts
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">My Receipts</h1>
      </div>

      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}

      {receipts.length === 0 ? (
        <div className="glass p-10 text-center text-sm text-slate-400">
          No receipts generated yet. Receipts appear automatically once deliveries are finalized.
        </div>
      ) : (
        <div className="grid gap-4 md:grid-cols-2">
          {receipts.map((r) => (
            <div key={r.id} className="glass space-y-3 p-5">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="inline-flex items-center gap-1.5 font-mono text-xs text-cyan-300">
                    <FileCheck2 className="h-4 w-4" />
                    {r.receipt_number}
                  </div>
                  <div className="mt-1 text-xs text-slate-400">
                    {r.machine_code} · {new Date(r.issued_at).toLocaleString()}
                  </div>
                </div>
                <span
                  className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold ${
                    r.verification_status === "VERIFIED"
                      ? "bg-emerald-500/15 text-emerald-200"
                      : r.verification_status === "SIMULATED"
                      ? "bg-amber-500/15 text-amber-200"
                      : "bg-rose-500/15 text-rose-200"
                  }`}
                >
                  {r.verification_status}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-2 rounded-xl bg-slate-950/60 p-3 font-mono text-[11px]">
                <div>
                  <div className="text-[10px] text-slate-500">Delivered</div>
                  <div className="text-white">{r.delivered_litres} L</div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-500">Charge</div>
                  <div className="text-emerald-300">{formatINR(r.actual_charge)}</div>
                </div>
                <div>
                  <div className="text-[10px] text-slate-500">Refund</div>
                  <div className="text-amber-200">{formatINR(r.refund_amount)}</div>
                </div>
              </div>

              <div className="flex flex-wrap gap-2">
                <Link href={`/receipts/${r.transaction_id}`} className="btn-primary flex-1 py-1.5 text-xs">
                  View Receipt
                </Link>
                <Link
                  href={`/verify/${r.receipt_number}`}
                  className="btn-secondary py-1.5 text-xs"
                >
                  <ShieldCheck className="h-3.5 w-3.5" /> Verify
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function CustomerReceiptsPage() {
  return (
    <ProtectedRoute>
      <CustomerReceiptsContent />
    </ProtectedRoute>
  );
}
