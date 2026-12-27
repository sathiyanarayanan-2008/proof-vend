"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Plus, Power, RefreshCcw } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch, formatINR } from "@/lib/api";

export default function OperatorMachinesPage() {
  const { token } = useAuth();
  const [machines, setMachines] = useState<any[]>([]);
  const [showAdd, setShowAdd] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState({
    machine_code: "",
    name: "",
    location: "",
    operating_mode: "HARDWARE",
    tank_capacity_litres: "100",
    tank_level_litres: "0",
    price_per_litre: "2.00",
  });

  const load = useCallback(async () => {
    try {
      setError(null);
      const data = await apiFetch<any[]>("/api/machines", { token });
      setMachines(data);
    } catch (e: any) {
      setError(e.message);
    }
  }, [token]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleCreate(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setMsg(null);
    try {
      await apiFetch("/api/machines", {
        method: "POST",
        token,
        body: JSON.stringify({
          ...form,
          tank_capacity_litres: Number(form.tank_capacity_litres),
          tank_level_litres: Number(form.tank_level_litres),
          price_per_litre: Number(form.price_per_litre),
        }),
      });
      setMsg(`Machine ${form.machine_code.toUpperCase()} registered.`);
      setShowAdd(false);
      setForm({ ...form, machine_code: "", name: "", location: "" });
      load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  async function toggleEnabled(m: any) {
    try {
      await apiFetch(`/api/machines/${m.id}`, {
        method: "PATCH",
        token,
        body: JSON.stringify({
          is_enabled: !m.is_enabled,
          status: m.is_enabled ? "DISABLED" : "AVAILABLE",
        }),
      });
      setMsg(`Machine ${m.machine_code} ${m.is_enabled ? "deactivated" : "activated"}.`);
      load();
    } catch (err: any) {
      setError(err.message);
    }
  }

  return (
    <OperatorShell
      title="Machine Management"
      subtitle="Register, configure, monitor, and activate/deactivate ProofVend vending units."
      actions={
        <div className="flex gap-2">
          <button onClick={load} className="btn-secondary py-1.5 text-xs">
            <RefreshCcw className="h-3.5 w-3.5" />
          </button>
          <button onClick={() => setShowAdd((v) => !v)} className="btn-primary py-1.5 text-xs">
            <Plus className="h-3.5 w-3.5" /> Register Machine
          </button>
        </div>
      }
    >
      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}
      {msg && <div className="glass border-emerald-400/40 p-4 text-xs text-emerald-200">{msg}</div>}

      {showAdd && (
        <form onSubmit={handleCreate} className="glass grid gap-3 p-5 sm:grid-cols-2 lg:grid-cols-3">
          <input
            required
            placeholder="Code (e.g. PV-M03)"
            value={form.machine_code}
            onChange={(e) => setForm({ ...form, machine_code: e.target.value })}
            className="input-field font-mono text-xs"
          />
          <input
            required
            placeholder="Machine Name"
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            className="input-field text-xs"
          />
          <input
            required
            placeholder="Location"
            value={form.location}
            onChange={(e) => setForm({ ...form, location: e.target.value })}
            className="input-field text-xs"
          />
          <select
            value={form.operating_mode}
            onChange={(e) => setForm({ ...form, operating_mode: e.target.value })}
            className="input-field text-xs"
          >
            <option value="HARDWARE">HARDWARE (ESP32)</option>
            <option value="SIMULATION">SIMULATION (Demo)</option>
          </select>
          <input
            type="number"
            step="1"
            min="1"
            placeholder="Capacity (L)"
            value={form.tank_capacity_litres}
            onChange={(e) => setForm({ ...form, tank_capacity_litres: e.target.value })}
            className="input-field font-mono text-xs"
          />
          <input
            type="number"
            step="0.5"
            min="0.5"
            placeholder="Price / L (₹)"
            value={form.price_per_litre}
            onChange={(e) => setForm({ ...form, price_per_litre: e.target.value })}
            className="input-field font-mono text-xs"
          />
          <div className="flex gap-2 sm:col-span-2 lg:col-span-3">
            <button type="submit" className="btn-primary py-2 text-xs">
              Save Machine (Requires Operator JWT)
            </button>
            <button type="button" onClick={() => setShowAdd(false)} className="btn-secondary py-2 text-xs">
              Cancel
            </button>
          </div>
        </form>
      )}

      <div className="glass overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-5 py-3">Machine</th>
                <th className="px-4 py-3">Device ID</th>
                <th className="px-4 py-3">Mode</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Health</th>
                <th className="px-4 py-3 text-right">Rate</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06]">
              {machines.map((m) => (
                <tr key={m.id} className="hover:bg-white/[0.03]">
                  <td className="px-5 py-3">
                    <div className="font-mono font-semibold text-cyan-300">{m.machine_code}</div>
                    <div className="text-white">{m.name}</div>
                    <div className="text-[11px] text-slate-400">{m.location}</div>
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-300">
                    {m.device?.device_uid || "Unlinked"}
                  </td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        m.operating_mode === "HARDWARE"
                          ? "bg-emerald-500/15 text-emerald-200"
                          : "bg-amber-500/15 text-amber-200"
                      }`}
                    >
                      {m.operating_mode}
                    </span>
                  </td>
                  <td className="px-4 py-3 font-mono text-slate-200">{m.status}</td>
                  <td className="px-4 py-3 font-mono text-slate-300">
                    {m.device?.connection_status || "OFFLINE"} / {m.device?.sensor_status || "—"}
                  </td>
                  <td className="px-4 py-3 text-right font-mono text-emerald-300">
                    {formatINR(m.price_per_litre)}/L
                  </td>
                  <td className="px-5 py-3 text-right">
                    <div className="inline-flex items-center gap-2">
                      <button
                        onClick={() => toggleEnabled(m)}
                        className="rounded-lg border border-white/15 bg-white/5 p-1.5 hover:border-cyan-400/50"
                        title={m.is_enabled ? "Deactivate" : "Activate"}
                      >
                        <Power
                          className={`h-3.5 w-3.5 ${m.is_enabled ? "text-emerald-300" : "text-rose-400"}`}
                        />
                      </button>
                      <Link
                        href={`/operator/machines/${m.id}`}
                        className="font-medium text-cyan-300 hover:underline"
                      >
                        Inspect →
                      </Link>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </OperatorShell>
  );
}
