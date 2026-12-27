"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ArrowLeft, RefreshCcw } from "lucide-react";
import { Area, AreaChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch, formatINR } from "@/lib/api";

const Dispenser3D = dynamic(
  () => import("@/components/Dispenser3D").then((m) => m.Dispenser3D),
  { ssr: false, loading: () => <div className="glass h-[320px] animate-pulse" /> }
);

export default function OperatorMachineDetailPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id || "";
  const { token } = useAuth();
  const [data, setData] = useState<any | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    if (!id) return;
    try {
      setErr(null);
      const res = await apiFetch(`/api/machines/${id}/details`, { token });
      setData(res);
    } catch (e: any) {
      setErr(e.message);
    }
  }, [id, token]);

  useEffect(() => {
    load();
  }, [load]);

  async function sendCmd(command_type: string) {
    if (!data?.machine) return;
    try {
      await apiFetch(`/api/v2/machines/${data.machine.machine_code}/commands`, {
        method: "POST",
        token,
        body: JSON.stringify({ command_type }),
      });
      setMsg(`Command ${command_type} issued.`);
      load();
    } catch (e: any) {
      setErr(e.message);
    }
  }

  const m = data?.machine;
  const pct =
    m && Number(m.tank_capacity_litres) > 0
      ? (Number(m.tank_level_litres) / Number(m.tank_capacity_litres)) * 100
      : 0;
  const telChart = (data?.telemetry_history || [])
    .slice()
    .reverse()
    .map((r: any, idx: number) => ({
      idx: idx + 1,
      flow: Number(r.flow_rate_lpm),
      litres: Number(r.delivered_litres),
    }));

  return (
    <OperatorShell
      title={m ? `${m.machine_code} — ${m.name}` : "Machine Diagnostics"}
      subtitle={m ? `${m.location} · ${m.operating_mode} MODE` : "Loading…"}
      actions={
        <div className="flex gap-2">
          <Link href="/operator/machines" className="btn-secondary py-1.5 text-xs">
            <ArrowLeft className="h-3.5 w-3.5" /> Back
          </Link>
          <button onClick={load} className="btn-secondary py-1.5 text-xs">
            <RefreshCcw className="h-3.5 w-3.5" />
          </button>
        </div>
      }
    >
      {err && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{err}</div>}
      {msg && <div className="glass border-emerald-400/40 p-4 text-xs text-emerald-200">{msg}</div>}

      {m && (
        <>
          <div className="grid gap-6 lg:grid-cols-12">
            <div className="lg:col-span-4">
              <Dispenser3D
                tankPercent={pct}
                flowRate={Number(m.device?.current_flow_rate || 0)}
                isFault={m.status === "FAULT_LOCKED"}
                isHardware={m.operating_mode === "HARDWARE"}
                height={340}
              />
            </div>

            <div className="space-y-4 lg:col-span-8">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                {[
                  ["Status", m.status],
                  ["Connection", m.device?.connection_status || "UNLINKED"],
                  ["Water Delivered", `${data.summary.total_litres_delivered} L`],
                  ["Verified Revenue", formatINR(data.summary.total_revenue_inr)],
                ].map(([k, v]) => (
                  <div key={k} className="glass p-4">
                    <div className="text-[10px] uppercase tracking-wider text-slate-400">{k}</div>
                    <div className="mt-1 font-display text-lg font-bold text-white">{v}</div>
                  </div>
                ))}
              </div>

              <div className="glass space-y-3 p-5 text-xs">
                <div className="flex flex-wrap justify-between gap-2">
                  <span className="font-mono text-slate-300">
                    Device UID: <strong className="text-cyan-300">{m.device?.device_uid || "None"}</strong> · FW:{" "}
                    {m.device?.firmware_version || "—"} · Last HB:{" "}
                    {m.device?.last_heartbeat_at
                      ? new Date(m.device.last_heartbeat_at).toLocaleString()
                      : "Never"}
                  </span>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button onClick={() => sendCmd("PING")} className="btn-secondary py-1.5 text-xs">
                    Ping Device
                  </button>
                  <button onClick={() => sendCmd("RESET_FAULT")} className="btn-secondary py-1.5 text-xs">
                    Reset Fault
                  </button>
                  <button
                    onClick={() => sendCmd("EMERGENCY_SHUTDOWN")}
                    className="rounded-xl border border-rose-500/40 bg-rose-500/15 px-3 py-1.5 text-xs font-medium text-rose-200 hover:bg-rose-500/25"
                  >
                    Emergency Safe Shutdown
                  </button>
                </div>
              </div>

              <div className="glass p-5">
                <h2 className="mb-3 font-display text-sm font-semibold text-white">
                  Sensor Flow History (L/min)
                </h2>
                {telChart.length === 0 ? (
                  <p className="py-10 text-center text-xs text-slate-500">
                    No sensor telemetry recorded for this machine yet.
                  </p>
                ) : (
                  <div className="h-44">
                    <ResponsiveContainer width="100%" height="100%">
                      <AreaChart data={telChart}>
                        <XAxis dataKey="idx" stroke="#64748b" fontSize={10} />
                        <YAxis stroke="#64748b" fontSize={10} />
                        <Tooltip contentStyle={{ backgroundColor: "#060d1f", border: "1px solid rgba(34,211,238,0.3)", borderRadius: 10 }} />
                        <Area type="monotone" dataKey="flow" stroke="#22d3ee" fill="rgba(34,211,238,0.2)" name="Flow L/min" />
                      </AreaChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="grid gap-6 lg:grid-cols-2">
            <div className="glass overflow-hidden">
              <div className="border-b border-white/10 px-5 py-3 font-display text-sm font-semibold text-white">
                Historical Transactions ({data.transactions.length})
              </div>
              <div className="divide-y divide-white/[0.06] font-mono text-xs">
                {data.transactions.map((t: any) => (
                  <div key={t.id} className="flex items-center justify-between px-5 py-2.5">
                    <div>
                      <span className="text-white">{t.reference_code}</span>{" "}
                      <span className="text-slate-500">({t.status})</span>
                    </div>
                    <div className="text-cyan-300">
                      {t.delivered_litres}L · {formatINR(t.actual_charge)}
                    </div>
                  </div>
                ))}
                {data.transactions.length === 0 && (
                  <div className="p-6 text-center font-sans text-slate-500">No transactions yet.</div>
                )}
              </div>
            </div>

            <div className="glass overflow-hidden">
              <div className="border-b border-white/10 px-5 py-3 font-display text-sm font-semibold text-white">
                Fault & Command History
              </div>
              <div className="divide-y divide-white/[0.06] text-xs">
                {data.fault_history.map((f: any) => (
                  <div key={f.id} className="px-5 py-2.5">
                    <span className="font-mono font-semibold text-rose-300">{f.fault_code}</span>{" "}
                    <span className="text-slate-400">({f.severity})</span>
                    <div className="text-[11px] text-slate-300">{f.message}</div>
                  </div>
                ))}
                {data.command_history.map((c: any) => (
                  <div key={c.id} className="flex justify-between px-5 py-2 font-mono text-[11px] text-slate-300">
                    <span>CMD: {c.command_type}</span>
                    <span className="text-cyan-300">{c.status}</span>
                  </div>
                ))}
              </div>
            </div>
          </div>
        </>
      )}
    </OperatorShell>
  );
}
