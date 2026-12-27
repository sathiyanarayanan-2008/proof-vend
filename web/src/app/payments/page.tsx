"use client";

import { useEffect, useState } from "react";
import { CreditCard, Loader2, RefreshCcw } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch, formatINR } from "@/lib/api";

function CustomerPaymentsContent() {
  const { token } = useAuth();
  const [payments, setPayments] = useState<any[]>([]);
  const [refunds, setRefunds] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    Promise.all([
      apiFetch<any[]>("/api/payments", { token }),
      apiFetch<any[]>("/api/refunds", { token }),
    ])
      .then(([p, r]) => {
        setPayments(p);
        setRefunds(r);
      })
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return (
      <div className="flex min-h-[45vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Loading payment & refund ledger…
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
          Customer Ledger
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">
          Payments & Refund Status
        </h1>
      </div>

      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}

      <div className="glass overflow-hidden">
        <div className="flex items-center gap-2 border-b border-white/10 px-5 py-3.5 font-display text-sm font-semibold text-white">
          <CreditCard className="h-4 w-4 text-cyan-300" /> Payment History ({payments.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-5 py-3">Order ID</th>
                <th className="px-4 py-3">Provider</th>
                <th className="px-4 py-3 text-right">Amount</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-5 py-3">Verification</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] font-mono">
              {payments.map((p) => (
                <tr key={p.id}>
                  <td className="px-5 py-3 text-white">{p.gateway_order_id}</td>
                  <td className="px-4 py-3 text-slate-300">{p.provider}</td>
                  <td className="px-4 py-3 text-right text-cyan-300">{formatINR(p.amount)}</td>
                  <td className="px-4 py-3 text-violet-200">{p.status}</td>
                  <td className="px-5 py-3 text-[11px] text-slate-300">
                    Sig: {p.signature_verified ? "OK" : "—"} · Hook: {p.webhook_verified ? "OK" : "—"}
                  </td>
                </tr>
              ))}
              {payments.length === 0 && (
                <tr>
                  <td colSpan={5} className="p-8 text-center font-sans text-slate-400">
                    No payment records yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>

      <div className="glass overflow-hidden">
        <div className="flex items-center gap-2 border-b border-white/10 px-5 py-3.5 font-display text-sm font-semibold text-white">
          <RefreshCcw className="h-4 w-4 text-amber-300" /> Refund Status ({refunds.length})
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-5 py-3">Type</th>
                <th className="px-4 py-3 text-right">Due</th>
                <th className="px-4 py-3 text-right">Processed</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-5 py-3">Reason</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] font-mono">
              {refunds.map((r) => (
                <tr key={r.id}>
                  <td className="px-5 py-3 text-white">{r.refund_type}</td>
                  <td className="px-4 py-3 text-right text-amber-200">{formatINR(r.amount_due)}</td>
                  <td className="px-4 py-3 text-right text-emerald-300">{formatINR(r.amount_processed)}</td>
                  <td className="px-4 py-3 text-cyan-200">{r.status}</td>
                  <td className="px-5 py-3 font-sans text-slate-300">{r.reason}</td>
                </tr>
              ))}
              {refunds.length === 0 && (
                <tr>
                  <td colSpan={5} className="p-8 text-center font-sans text-slate-400">
                    No refund records yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

export default function CustomerPaymentsPage() {
  return (
    <ProtectedRoute>
      <CustomerPaymentsContent />
    </ProtectedRoute>
  );
}
