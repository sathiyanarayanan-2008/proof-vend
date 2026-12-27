"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CreditCard, RefreshCcw } from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch, formatINR } from "@/lib/api";

export default function OperatorPaymentsPage() {
  const { token } = useAuth();
  const [analytics, setAnalytics] = useState<any | null>(null);
  const [payments, setPayments] = useState<any[]>([]);
  const [refunds, setRefunds] = useState<any[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const [an, p, r] = await Promise.all([
        apiFetch("/api/analytics/payments", { token }),
        apiFetch<any[]>("/api/payments", { token }),
        apiFetch<any[]>("/api/refunds", { token }),
      ]);
      setAnalytics(an);
      setPayments(p);
      setRefunds(r);
    } catch (e: any) {
      setError(e.message);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  async function retryRefund(id: string) {
    setError(null);
    setMsg(null);
    try {
      const res = await apiFetch(`/api/refunds/${id}/process`, { method: "POST", token });
      setMsg(`Refund status: ${res.refund.status}`);
      load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  const chartData = Object.entries(analytics?.refund_status_breakdown || {}).map(([name, value]) => ({
    name,
    count: Number(value),
  }));

  return (
    <OperatorShell
      title="Payments & Refund Engine"
      subtitle="Razorpay Test Mode verification, webhook replay log, and provider-confirmed refunds."
      actions={
        <button onClick={load} className="btn-secondary py-1.5 text-xs">
          <RefreshCcw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}
      {msg && <div className="glass border-emerald-400/40 p-4 text-xs text-emerald-200">{msg}</div>}

      {analytics && (
        <>
          {!analytics.razorpay_configured && (
            <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-xs text-amber-100">
              <AlertTriangle className="mr-1 inline h-4 w-4 text-amber-300" />
              <strong>Razorpay Test Keys Unconfigured:</strong> Strict refund endpoint refuses to mark
              refunds as <code className="font-mono">PROCESSED</code> without provider confirmation.
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ["Total Payments", analytics.total_payments, `${analytics.signature_verified_count} sig-verified`],
              ["Captured Volume", formatINR(analytics.total_captured_inr), `${analytics.webhook_verified_count} webhook-verified`],
              ["Refunds Due", formatINR(analytics.total_refund_due_inr), `${analytics.total_refund_records} records`],
              ["Failed Refunds", analytics.failed_refunds_count, `${analytics.webhooks_recorded} webhooks logged`],
            ].map(([label, val, sub]) => (
              <div key={String(label)} className="glass p-5">
                <div className="text-[11px] uppercase tracking-wider text-slate-400">{label}</div>
                <div className="mt-2 font-display text-2xl font-bold text-white">{val}</div>
                <div className="mt-1 text-[11px] text-slate-400">{sub}</div>
              </div>
            ))}
          </div>

          {chartData.length > 0 && (
            <div className="glass p-5">
              <h2 className="mb-3 font-display text-sm font-semibold text-white">
                Refund Status Breakdown
              </h2>
              <div className="h-48">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                    <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
                    <YAxis stroke="#94a3b8" fontSize={11} allowDecimals={false} />
                    <Tooltip contentStyle={{ backgroundColor: "#060d1f", border: "1px solid rgba(34,211,238,0.3)", borderRadius: 10 }} />
                    <Bar dataKey="count" fill="#a78bfa" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </>
      )}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="glass overflow-hidden">
          <div className="flex items-center gap-2 border-b border-white/10 px-5 py-3 text-sm font-semibold text-white">
            <CreditCard className="h-4 w-4 text-cyan-300" /> Payments ({payments.length})
          </div>
          <div className="divide-y divide-white/[0.06] font-mono text-xs">
            {payments.map((p) => (
              <div key={p.id} className="flex items-center justify-between gap-2 px-5 py-3">
                <div>
                  <div className="text-white">{p.gateway_order_id}</div>
                  <div className="text-[10px] text-slate-400">
                    {p.provider} · Sig:{p.signature_verified ? "OK" : "NO"} · Hook:{p.webhook_verified ? "OK" : "NO"}
                  </div>
                </div>
                <div className="text-right">
                  <div className="text-emerald-300">{formatINR(p.amount)}</div>
                  <div className="text-[10px] text-violet-200">{p.status}</div>
                </div>
              </div>
            ))}
          </div>
        </div>

        <div className="glass overflow-hidden">
          <div className="flex items-center gap-2 border-b border-white/10 px-5 py-3 text-sm font-semibold text-white">
            <RefreshCcw className="h-4 w-4 text-amber-300" /> Refund Management ({refunds.length})
          </div>
          <div className="divide-y divide-white/[0.06] text-xs">
            {refunds.map((r) => (
              <div key={r.id} className="flex items-center justify-between gap-3 px-5 py-3">
                <div>
                  <div className="font-mono font-semibold text-white">
                    {r.refund_type} · {formatINR(r.amount_due)}{" "}
                    <span className="text-cyan-300">[{r.status}]</span>
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {r.reason} · Retries: {r.retry_count}
                  </div>
                  {r.failure_reason && (
                    <div className="text-[10px] text-rose-300">Error: {r.failure_reason}</div>
                  )}
                </div>
                {["ELIGIBLE", "FAILED", "DUE"].includes(r.status) && (
                  <button onClick={() => retryRefund(r.id)} className="btn-secondary py-1 text-[11px]">
                    Process
                  </button>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    </OperatorShell>
  );
}
