"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  Cpu,
  Droplets,
  Gauge,
  IndianRupee,
  RefreshCcw,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { useLiveStream, type LiveEvent } from "@/components/useLiveStream";
import { apiFetch, formatINR } from "@/lib/api";

export default function OperatorCommandCentrePage() {
  const { token } = useAuth();
  const [overview, setOverview] = useState<any | null>(null);
  const [machineStats, setMachineStats] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const [ov, ms] = await Promise.all([
        apiFetch("/api/analytics/overview", { token }),
        apiFetch("/api/analytics/machines", { token }),
      ]);
      setOverview(ov);
      setMachineStats(ms.machines || []);
    } catch (e: any) {
      setError(e.message);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const { connected, events } = useLiveStream(
    useCallback(
      (ev: LiveEvent) => {
        if (["device_heartbeat", "device_telemetry", "v2_transaction", "v2_device"].includes(ev.event)) {
          load();
        }
      },
      [load]
    )
  );

  return (
    <OperatorShell
      wsConnected={connected}
      title="Command Centre"
      subtitle="Live fleet telemetry, KPIs, and device health queried directly from FastAPI."
      actions={
        <button onClick={load} className="btn-secondary py-1.5 text-xs">
          <RefreshCcw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      {error && (
        <div className="glass border-rose-400/40 p-4 text-sm text-rose-200">{error}</div>
      )}

      {/* 8 Live KPI Cards */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Registered Machines", val: overview?.total_machines ?? "—", sub: `${overview?.active_machines ?? 0} active`, icon: Cpu, cls: "text-cyan-300" },
          { label: "Offline / Locked", val: overview?.offline_machines ?? "—", sub: `${overview?.online_devices ?? 0}/${overview?.total_devices ?? 0} ESP32 online`, icon: WifiOff, cls: "text-amber-300" },
          { label: "Total Transactions", val: overview?.total_transactions ?? "—", sub: `${overview?.simulated_transactions ?? 0} sim · ${overview?.hardware_transactions ?? 0} hw`, icon: Activity, cls: "text-violet-300" },
          { label: "Water Delivered", val: overview ? `${overview.total_water_delivered_litres} L` : "—", sub: `${overview?.completed_transactions ?? 0} completed`, icon: Droplets, cls: "text-sky-300" },
          { label: "Verified Revenue", val: overview ? formatINR(overview.total_revenue) : "—", sub: overview ? `Collected ${formatINR(overview.total_amount_collected)}` : "—", icon: IndianRupee, cls: "text-emerald-300" },
          { label: "Refunds Due", val: overview ? formatINR(overview.total_refunds_due) : "—", sub: overview ? `${formatINR(overview.total_refunds_processed)} processed` : "—", icon: RefreshCcw, cls: "text-amber-200" },
          { label: "Open Faults", val: overview?.open_faults ?? "—", sub: `${overview?.critical_faults ?? 0} critical`, icon: ShieldAlert, cls: "text-rose-300" },
          { label: "HW-Verified Devices", val: overview?.hardware_verified_devices ?? "—", sub: "Authenticated ESP32", icon: Gauge, cls: "text-emerald-300" },
        ].map((kpi) => (
          <div key={kpi.label} className="glass p-5 transition hover:border-cyan-400/30">
            <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-400">
              <span>{kpi.label}</span>
              <kpi.icon className={`h-4 w-4 ${kpi.cls}`} />
            </div>
            <div className={`mt-2 font-display text-2xl font-bold tabular-nums ${kpi.cls}`}>
              {kpi.val}
            </div>
            <div className="mt-1 text-[11px] text-slate-400">{kpi.sub}</div>
          </div>
        ))}
      </div>

      {/* Live Device Monitoring Cards + WS Feed */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="space-y-3 lg:col-span-8">
          <h2 className="font-display text-lg font-semibold text-white">
            Live Machine & ESP32 Fleet Health
          </h2>
          <div className="grid gap-4 md:grid-cols-2">
            {machineStats.map((m) => (
              <Link
                key={m.id}
                href={`/operator/machines/${m.id}`}
                className="glass group block space-y-3 p-5 transition hover:border-cyan-400/40"
              >
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="font-mono text-xs text-cyan-300">{m.machine_code}</span>
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                          m.operating_mode === "HARDWARE"
                            ? "bg-emerald-500/15 text-emerald-200"
                            : "bg-amber-500/15 text-amber-200"
                        }`}
                      >
                        {m.operating_mode}
                      </span>
                    </div>
                    <h3 className="mt-1 font-display text-base font-semibold text-white">
                      {m.name}
                    </h3>
                    <p className="text-[11px] text-slate-400">{m.location}</p>
                  </div>
                  <span
                    className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                      m.connection_status === "ONLINE"
                        ? "bg-emerald-500/15 text-emerald-200"
                        : "bg-rose-500/15 text-rose-200"
                    }`}
                  >
                    {m.connection_status === "ONLINE" ? (
                      <Wifi className="h-3 w-3" />
                    ) : (
                      <WifiOff className="h-3 w-3" />
                    )}
                    {m.connection_status}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-2 rounded-xl bg-slate-950/60 p-2.5 text-center font-mono text-[11px]">
                  <div>
                    <div className="text-[10px] text-slate-500">Status</div>
                    <div className="text-white">{m.status}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Pump</div>
                    <div className="text-cyan-200">{m.pump_status}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-500">Sensor</div>
                    <div className="text-violet-200">{m.sensor_status}</div>
                  </div>
                </div>

                <div>
                  <div className="flex justify-between text-[11px] text-slate-400">
                    <span>Tank ({m.tank_percent}%)</span>
                    <span className="font-mono text-slate-200">
                      {m.tank_level_litres}/{m.tank_capacity_litres} L
                    </span>
                  </div>
                  <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={`h-full rounded-full ${
                        m.tank_percent < 20 ? "bg-amber-400" : "bg-gradient-to-r from-cyan-400 to-violet-400"
                      }`}
                      style={{ width: `${Math.max(0, Math.min(100, m.tank_percent))}%` }}
                    />
                  </div>
                </div>
              </Link>
            ))}
          </div>
        </div>

        {/* Real-time WebSocket Stream */}
        <div className="glass flex flex-col p-5 lg:col-span-4">
          <div className="flex items-center justify-between border-b border-white/10 pb-3">
            <h2 className="font-display text-sm font-semibold text-white">
              Real-Time Event Feed
            </h2>
            <span className="font-mono text-[10px] text-cyan-300">/ws/live</span>
          </div>
          <div className="mt-3 flex-1 space-y-2 overflow-y-auto font-mono text-[10px]">
            {events.length === 0 ? (
              <p className="py-16 text-center text-slate-500">
                Listening for live WebSocket events… No fabricated telemetry is shown.
              </p>
            ) : (
              events.map((ev, i) => (
                <div key={i} className="rounded-lg bg-slate-950/70 p-2">
                  <div className="flex justify-between text-cyan-300">
                    <span>{ev.event}</span>
                    <span className="text-slate-500">
                      {new Date(ev.timestamp).toLocaleTimeString()}
                    </span>
                  </div>
                  <div className="mt-0.5 truncate text-slate-300">
                    {JSON.stringify(ev.payload)}
                  </div>
                </div>
              ))
            )}
          </div>
        </div>
      </div>
    </OperatorShell>
  );
}
