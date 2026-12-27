"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch } from "@/lib/api";

export default function OperatorAnalyticsPage() {
  const { token } = useAuth();
  const [period, setPeriod] = useState<"daily" | "weekly" | "monthly">("daily");
  const [revSeries, setRevSeries] = useState<any[]>([]);
  const [consSeries, setConsSeries] = useState<any[]>([]);
  const [machines, setMachines] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const [rev, cons, ms] = await Promise.all([
        apiFetch(`/api/analytics/revenue?period=${period}`, { token }),
        apiFetch("/api/analytics/consumption?days=30", { token }),
        apiFetch("/api/analytics/machines", { token }),
      ]);
      setRevSeries(
        (rev.series || []).map((r: any) => ({
          ...r,
          revenue: Number(r.revenue),
          refund_due: Number(r.refund_due),
        }))
      );
      setConsSeries(
        (cons.series || []).map((c: any) => ({
          ...c,
          simulated_litres: Number(c.simulated_litres),
          hardware_litres: Number(c.hardware_litres),
        }))
      );
      setMachines(
        (ms.machines || []).map((m: any) => ({
          name: m.machine_code,
          litres: Number(m.litres_delivered),
          tx: m.transactions_count,
          revenue: Number(m.revenue_inr),
        }))
      );
    } catch (e: any) {
      setError(e.message);
    }
  }, [period, token]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <OperatorShell
      title="Revenue & Utilization Analytics"
      subtitle="Interactive Recharts visualizations computed directly from database records."
      actions={
        <div className="flex rounded-xl border border-white/15 bg-slate-950/60 p-1 text-xs">
          {(["daily", "weekly", "monthly"] as const).map((p) => (
            <button
              key={p}
              onClick={() => setPeriod(p)}
              className={`rounded-lg px-3 py-1 capitalize transition ${
                period === p ? "bg-cyan-400/20 text-cyan-200" : "text-slate-400 hover:text-white"
              }`}
            >
              {p}
            </button>
          ))}
        </div>
      }
    >
      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}

      <div className="grid gap-6 lg:grid-cols-2">
        <div className="glass p-6">
          <h2 className="mb-4 font-display text-base font-semibold text-white">
            Revenue vs Refund Due ({period})
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={revSeries}>
                <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                <XAxis dataKey="period" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#060d1f", border: "1px solid rgba(34,211,238,0.3)", borderRadius: 10 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="revenue" fill="#22d3ee" name="Revenue (₹)" radius={[6, 6, 0, 0]} />
                <Bar dataKey="refund_due" fill="#a78bfa" name="Refund Due (₹)" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="glass p-6">
          <h2 className="mb-4 font-display text-base font-semibold text-white">
            Water Consumption: Simulated vs Hardware (L)
          </h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={consSeries}>
                <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
                <XAxis dataKey="date" stroke="#94a3b8" fontSize={11} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: "#060d1f", border: "1px solid rgba(34,211,238,0.3)", borderRadius: 10 }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Area type="monotone" dataKey="simulated_litres" stroke="#fbbf24" fill="rgba(251,191,36,0.2)" name="Simulated (L)" />
                <Area type="monotone" dataKey="hardware_litres" stroke="#34d399" fill="rgba(52,211,153,0.25)" name="Hardware ESP32 (L)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="glass p-6">
        <h2 className="mb-4 font-display text-base font-semibold text-white">
          Machine Utilization (Litres Delivered & Transactions)
        </h2>
        <div className="h-64">
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={machines}>
              <CartesianGrid stroke="rgba(148,163,184,0.08)" vertical={false} />
              <XAxis dataKey="name" stroke="#94a3b8" fontSize={11} />
              <YAxis stroke="#94a3b8" fontSize={11} />
              <Tooltip contentStyle={{ backgroundColor: "#060d1f", border: "1px solid rgba(167,139,250,0.3)", borderRadius: 10 }} />
              <Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="litres" fill="#06b6d4" name="Litres Delivered" radius={[6, 6, 0, 0]} />
              <Bar dataKey="tx" fill="#8b5cf6" name="Transactions" radius={[6, 6, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </div>
      </div>
    </OperatorShell>
  );
}
