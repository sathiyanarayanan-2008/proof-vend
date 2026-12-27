"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import {
  ArrowRight,
  Droplets,
  IndianRupee,
  Loader2,
  QrCode,
  RefreshCcw,
  ShoppingBag,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch, formatINR } from "@/lib/api";

function DashboardContent() {
  const { token, profile } = useAuth();
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    apiFetch("/api/customer/dashboard", { token })
      .then(setData)
      .catch((err) => setError(err.message))
      .finally(() => setLoading(false));
  }, [token]);

  if (loading) {
    return (
      <div className="flex min-h-[45vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Loading your dashboard from backend…
      </div>
    );
  }

  if (error) {
    return (
      <div className="glass border-rose-400/40 p-6 text-sm text-rose-200">
        Failed to load dashboard: {error}
      </div>
    );
  }

  const stats = data?.stats;
  const activeTx = data?.active_transaction;
  const recent = data?.recent_transactions || [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
            Customer Dashboard
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold text-white">
            Welcome back, {data?.user?.full_name || profile?.full_name || "Customer"}
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            All metrics below are computed strictly by the FastAPI backend for your account.
          </p>
        </div>
        <Link href="/scan" className="btn-primary">
          <QrCode className="h-4 w-4" />
          Scan Machine QR
        </Link>
      </div>

      {/* KPI Strip */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <div className="glass p-5">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            Total Purchases <ShoppingBag className="h-4 w-4 text-cyan-300" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-white tabular-nums">
            {stats?.total_purchases ?? 0}
          </div>
        </div>
        <div className="glass p-5">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            Litres Consumed <Droplets className="h-4 w-4 text-sky-300" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-cyan-300 tabular-nums">
            {stats?.total_litres_consumed ?? "0.000"} L
          </div>
        </div>
        <div className="glass p-5">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            Actual Charges <IndianRupee className="h-4 w-4 text-emerald-300" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-emerald-300 tabular-nums">
            {formatINR(stats?.total_actual_charge)}
          </div>
        </div>
        <div className="glass p-5">
          <div className="flex items-center justify-between text-xs uppercase tracking-wider text-slate-400">
            Refund Due <RefreshCcw className="h-4 w-4 text-amber-300" />
          </div>
          <div className="mt-2 font-display text-3xl font-bold text-amber-200 tabular-nums">
            {formatINR(stats?.total_refund_due)}
          </div>
        </div>
      </div>

      {/* Active Transaction Card */}
      {activeTx && (
        <div className="glass flex flex-wrap items-center justify-between gap-4 border-cyan-400/35 p-5">
          <div>
            <span className="font-mono text-[11px] uppercase tracking-wider text-cyan-300">
              Active Transaction · {activeTx.status}
            </span>
            <h2 className="mt-1 font-display text-lg font-semibold text-white">
              {activeTx.reference_code} — {activeTx.machine_code}
            </h2>
            <p className="text-xs text-slate-300">
              Requested {activeTx.requested_litres} L · Estimated {formatINR(activeTx.estimated_amount)} · Payment:{" "}
              {activeTx.payment_status}
            </p>
          </div>
          <Link href={`/machines/${activeTx.machine_code}`} className="btn-secondary text-xs">
            View Machine <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      )}

      {/* Recent Transactions */}
      <div className="glass overflow-hidden">
        <div className="flex items-center justify-between border-b border-white/[0.08] px-6 py-4">
          <h2 className="font-display text-base font-semibold text-white">
            Recent Transactions
          </h2>
          <Link href="/history" className="text-xs font-medium text-cyan-300 hover:underline">
            View All →
          </Link>
        </div>
        {recent.length === 0 ? (
          <div className="p-8 text-center text-sm text-slate-400">
            No purchases yet. Scan a machine QR code to create your first water order.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-5 py-3">Reference</th>
                  <th className="px-4 py-3">Machine</th>
                  <th className="px-4 py-3 text-right">Requested</th>
                  <th className="px-4 py-3 text-right">Delivered</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-5 py-3 text-right">Receipt</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06] font-mono">
                {recent.map((tx: any) => (
                  <tr key={tx.id} className="hover:bg-white/[0.03]">
                    <td className="px-5 py-3 text-white">{tx.reference_code}</td>
                    <td className="px-4 py-3 text-slate-300">{tx.machine_code}</td>
                    <td className="px-4 py-3 text-right text-slate-200">{tx.requested_litres} L</td>
                    <td className="px-4 py-3 text-right text-cyan-300">{tx.delivered_litres} L</td>
                    <td className="px-4 py-3 text-violet-200">{tx.status}</td>
                    <td className="px-5 py-3 text-right">
                      <Link href={`/receipts/${tx.id}`} className="text-cyan-300 hover:underline">
                        Open
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}

export default function CustomerDashboardPage() {
  return (
    <ProtectedRoute>
      <DashboardContent />
    </ProtectedRoute>
  );
}
