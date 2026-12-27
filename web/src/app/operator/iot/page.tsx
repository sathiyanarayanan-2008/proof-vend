"use client";

import { useCallback, useEffect, useState } from "react";
import { Cpu, FlaskConical, Gauge, Radio, RefreshCcw, Wifi, WifiOff } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { useLiveStream, type LiveEvent } from "@/components/useLiveStream";
import { apiFetch } from "@/lib/api";

export default function OperatorIotMonitorPage() {
  const { token } = useAuth();
  const [status, setStatus] = useState<any | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setErr(null);
      const data = await apiFetch("/api/iot/status", { token });
      setStatus(data);
    } catch (e: any) {
      setErr(e.message);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  const { connected } = useLiveStream(
    useCallback(
      (ev: LiveEvent) => {
        if (["device_telemetry", "device_heartbeat", "iot_activation"].includes(ev.event)) {
          load();
        }
      },
      [load]
    )
  );

  async function runSimPulse(node: any) {
    setErr(null);
    setMsg(null);
    try {
      const nextPulses = (node.last_pulse_count || 0) + 225; // +0.5 L @ 450 PPL
      const res = await apiFetch(`/api/iot/devices/${node.device_uid}/simulate-step`, {
        method: "POST",
        token,
        body: JSON.stringify({
          transaction_id: node.active_transaction?.id || null,
          pulse_count: nextPulses,
          flow_rate: 5.2,
          pump_status: "RUNNING",
          sensor_status: "OK",
        }),
      });
      setMsg(`[SIMULATION MODE] Sent +225 pulses → ${res.delivered_litres} L (is_simulated=true)`);
      load();
    } catch (e: any) {
      setErr(e.message);
    }
  }

  return (
    <OperatorShell
      wsConnected={connected}
      title="Live IoT & Delivery Verification"
      subtitle="MQTT topics, authenticated ESP32 telemetry, heartbeats, calibration & safety limits."
      actions={
        <button onClick={load} className="btn-secondary py-1.5 text-xs">
          <RefreshCcw className="h-3.5 w-3.5" /> Refresh
        </button>
      }
    >
      {err && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{err}</div>}
      {msg && <div className="glass border-amber-400/40 p-4 text-xs text-amber-100">{msg}</div>}

      {status && (
        <div className="grid gap-4 lg:grid-cols-12">
          <div className="glass space-y-2 p-5 text-xs lg:col-span-7">
            <div className="flex items-center justify-between">
              <span className="inline-flex items-center gap-2 font-display text-sm font-semibold text-white">
                <Radio className="h-4 w-4 text-cyan-300" /> MQTT Broker & Topic Map
              </span>
              <span
                className={`rounded-full px-2.5 py-0.5 font-mono text-[10px] font-semibold ${
                  status.mqtt.connected
                    ? "bg-emerald-500/15 text-emerald-200"
                    : "bg-amber-500/15 text-amber-200"
                }`}
              >
                {status.mqtt.connected
                  ? "BROKER CONNECTED"
                  : status.mqtt.enabled
                  ? "BROKER DISCONNECTED"
                  : "MQTT DISABLED (HTTP/WS ACTIVE)"}
              </span>
            </div>
            <div className="grid gap-1.5 rounded-xl bg-slate-950/70 p-3 font-mono text-[11px] text-cyan-200">
              {Object.entries(status.mqtt.topics).map(([k, v]) => (
                <div key={k} className="flex justify-between gap-2">
                  <span className="text-slate-400">{k}:</span>
                  <span className="truncate">{String(v)}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="glass space-y-2 p-5 text-xs lg:col-span-5">
            <div className="font-display text-sm font-semibold text-white">
              Automatic Pump Safety Limits
            </div>
            <div className="space-y-1.5 rounded-xl bg-slate-950/70 p-3 font-mono text-[11px] text-slate-300">
              <div>Heartbeat timeout: {status.safety_config.heartbeat_timeout_seconds}s</div>
              <div>Telemetry max age: {status.safety_config.telemetry_max_age_seconds}s</div>
              <div>Max dispense duration: {status.safety_config.max_dispense_duration_seconds}s</div>
            </div>
          </div>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-3">
        {(status?.nodes || []).map((n: any) => {
          const isHw = n.operating_mode === "HARDWARE";
          const tx = n.active_transaction;
          return (
            <div key={n.machine_id} className="glass flex flex-col justify-between space-y-4 p-5">
              <div className="space-y-3">
                <div className="flex items-start justify-between">
                  <div>
                    <div className="flex items-center gap-1.5 font-mono text-xs text-slate-400">
                      {isHw ? (
                        <Cpu className="h-3.5 w-3.5 text-emerald-300" />
                      ) : (
                        <FlaskConical className="h-3.5 w-3.5 text-amber-300" />
                      )}
                      {n.device_uid || "UNLINKED"}
                    </div>
                    <h3 className="mt-1 font-display text-base font-semibold text-white">
                      {n.machine_code} — {n.name}
                    </h3>
                  </div>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      isHw ? "bg-emerald-500/15 text-emerald-200" : "bg-amber-500/15 text-amber-200"
                    }`}
                  >
                    {isHw ? "HARDWARE" : "SIMULATION"}
                  </span>
                </div>

                <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-950/60 p-3 font-mono text-[11px]">
                  <div className="flex items-center gap-1">
                    {n.connection_status === "ONLINE" ? (
                      <Wifi className="h-3 w-3 text-emerald-300" />
                    ) : (
                      <WifiOff className="h-3 w-3 text-rose-300" />
                    )}
                    <span>{n.connection_status}</span>
                  </div>
                  <div className="flex items-center gap-1 text-cyan-200">
                    <Gauge className="h-3 w-3" /> {Number(n.current_flow_rate).toFixed(2)} L/m
                  </div>
                  <div className="text-slate-300">Pump: {n.pump_status}</div>
                  <div className="text-violet-200">Sensor: {n.sensor_status}</div>
                  <div className="col-span-2 text-slate-400">
                    Pulses: {n.last_pulse_count} · Cal: {n.pulses_per_litre} ppl × {n.calibration_factor}
                  </div>
                  <div className="col-span-2 text-[10px] text-slate-500">
                    Last HB:{" "}
                    {n.last_heartbeat_at ? new Date(n.last_heartbeat_at).toLocaleString() : "Never"}
                  </div>
                </div>

                {tx && (
                  <div className="space-y-1.5 rounded-xl border border-cyan-400/25 bg-cyan-400/5 p-3 text-[11px]">
                    <div className="flex justify-between font-mono text-cyan-200">
                      <span>{tx.reference_code}</span>
                      <span>{tx.progress_pct}%</span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-800">
                      <div
                        className="h-full rounded-full bg-cyan-400"
                        style={{ width: `${tx.progress_pct}%` }}
                      />
                    </div>
                    <div className="text-slate-400">
                      {tx.delivered_litres} / {tx.requested_litres} L ({tx.status})
                    </div>
                  </div>
                )}
              </div>

              {!isHw ? (
                <button onClick={() => runSimPulse(n)} className="btn-secondary w-full py-2 text-xs text-amber-200 border-amber-400/35">
                  <FlaskConical className="h-3.5 w-3.5" /> Inject Simulated +0.5 L Step
                </button>
              ) : (
                <div className="rounded-xl border border-emerald-400/20 bg-emerald-500/5 px-3 py-2 text-center text-[11px] text-emerald-200/80">
                  Hardware Mode — awaiting real ESP32 packets only
                </div>
              )}
            </div>
          );
        })}
      </div>
    </OperatorShell>
  );
}
