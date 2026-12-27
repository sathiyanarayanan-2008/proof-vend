"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, ShieldAlert } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch } from "@/lib/api";

export default function OperatorFaultsPage() {
  const { token } = useAuth();
  const [data, setData] = useState<{ summary: any; items: any[] }>({ summary: {}, items: [] });
  const [severity, setSeverity] = useState("ALL");
  const [statusFilter, setStatusFilter] = useState("ALL");
  const [notesById, setNotesById] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const sp = new URLSearchParams();
      if (severity !== "ALL") sp.set("severity", severity);
      if (statusFilter !== "ALL") sp.set("status", statusFilter);
      const res = await apiFetch(`/api/phase7/faults?${sp.toString()}`, { token });
      setData(res);
    } catch (e: any) {
      setError(e.message);
    }
  }, [severity, statusFilter, token]);

  useEffect(() => {
    load();
  }, [load]);

  async function ackFault(id: string) {
    try {
      setError(null);
      await apiFetch(`/api/phase7/faults/${id}/acknowledge`, { method: "POST", token });
      setMsg("Fault acknowledged.");
      load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function resolveFault(id: string) {
    const notes = (notesById[id] || "").trim();
    if (notes.length < 3) {
      setError("Please enter brief resolution notes (at least 3 characters) before resolving.");
      return;
    }
    try {
      setError(null);
      await apiFetch(`/api/phase7/faults/${id}/resolve`, {
        method: "POST",
        token,
        body: JSON.stringify({ resolution_notes: notes }),
      });
      setMsg("Fault resolved with notes.");
      load();
    } catch (e: any) {
      setError(e.message);
    }
  }

  const s = data.summary || {};

  return (
    <OperatorShell
      title="Fault Management Centre"
      subtitle="Lifecycle OPEN → ACKNOWLEDGED → RESOLVED with severity-tiered safety responses & audit trail."
    >
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          ["Total Faults", s.total ?? 0, "text-white"],
          ["Open Faults", s.open ?? 0, "text-amber-300"],
          ["Critical Unresolved", s.critical ?? 0, "text-rose-300"],
          ["Resolved", s.resolved ?? 0, "text-emerald-300"],
        ].map(([label, val, cls]) => (
          <div key={String(label)} className="glass p-5">
            <div className="text-[11px] uppercase tracking-wider text-slate-400">{label}</div>
            <div className={`mt-2 font-display text-3xl font-bold ${cls}`}>{val}</div>
          </div>
        ))}
      </div>

      <div className="glass flex flex-wrap gap-3 p-4">
        <select value={severity} onChange={(e) => setSeverity(e.target.value)} className="input-field w-auto text-xs">
          <option value="ALL">All Severities</option>
          <option value="CRITICAL">Critical</option>
          <option value="HIGH">High</option>
          <option value="MEDIUM">Medium</option>
          <option value="LOW">Low</option>
        </select>
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)} className="input-field w-auto text-xs">
          <option value="ALL">All Statuses</option>
          <option value="OPEN">OPEN</option>
          <option value="ACKNOWLEDGED">ACKNOWLEDGED</option>
          <option value="RESOLVED">RESOLVED</option>
        </select>
      </div>

      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}
      {msg && <div className="glass border-emerald-400/40 p-4 text-xs text-emerald-200">{msg}</div>}

      <div className="glass divide-y divide-white/[0.06] overflow-hidden">
        {data.items.length === 0 ? (
          <div className="p-10 text-center text-sm text-slate-400">No fault events match your filters.</div>
        ) : (
          data.items.map((f) => (
            <div key={f.id} className="space-y-3 p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <ShieldAlert className={`h-4 w-4 ${f.severity === "CRITICAL" ? "text-rose-400" : "text-amber-300"}`} />
                    <span className="font-mono text-xs font-bold text-white">{f.fault_code}</span>
                    <span className="rounded-full bg-white/10 px-2 py-0.5 font-mono text-[10px] text-slate-200">{f.severity}</span>
                    <span className="rounded-full bg-cyan-400/15 px-2 py-0.5 font-mono text-[10px] text-cyan-200">{f.status}</span>
                    <span className="font-mono text-[11px] text-slate-300">{f.machine_code}</span>
                    {f.is_simulated && <span className="rounded-full bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-200">SIMULATED</span>}
                  </div>
                  <p className="text-xs text-slate-300">{f.message}</p>
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-slate-500">
                    <span>{new Date(f.created_at).toLocaleString()}</span>
                    {f.safe_shutdown_triggered && (
                      <span className="inline-flex items-center gap-1 text-rose-300">
                        <AlertTriangle className="h-3 w-3" />
                        {f.stop_command_dispatched ? "Stop command queued" : "Offline — stop command NOT dispatched"}
                      </span>
                    )}
                  </div>
                  {f.resolution_notes && (
                    <p className="text-[11px] text-emerald-300">Resolution: {f.resolution_notes}</p>
                  )}
                </div>

                {f.is_resolved && (
                  <span className="inline-flex items-center gap-1 text-xs text-emerald-300">
                    <CheckCircle2 className="h-4 w-4" /> Resolved by {f.resolved_by}
                  </span>
                )}
              </div>

              {!f.is_resolved && (
                <div className="flex flex-wrap gap-2">
                  {f.status === "OPEN" && (
                    <button onClick={() => ackFault(f.id)} className="btn-secondary py-1.5 text-xs">
                      Acknowledge
                    </button>
                  )}
                  <input
                    value={notesById[f.id] || ""}
                    onChange={(e) => setNotesById((prev) => ({ ...prev, [f.id]: e.target.value }))}
                    placeholder="Enter resolution notes…"
                    className="input-field max-w-sm py-1.5 text-xs"
                  />
                  <button onClick={() => resolveFault(f.id)} className="btn-primary py-1.5 text-xs">
                    Resolve Fault
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </div>
    </OperatorShell>
  );
}
