"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Download, Search, ShieldCheck } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { API_URL, apiFetch, formatINR } from "@/lib/api";

export default function OperatorReceiptsPage() {
  const { token } = useAuth();
  const [receipts, setReceipts] = useState<any[]>([]);
  const [search, setSearch] = useState("");
  const [vStatus, setVStatus] = useState("ALL");
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const sp = new URLSearchParams();
      if (search.trim()) sp.set("search", search.trim());
      if (vStatus !== "ALL") sp.set("verification_status", vStatus);
      const data = await apiFetch<any[]>(`/api/receipts?${sp.toString()}`, { token });
      setReceipts(data);
    } catch (e: any) {
      setError(e.message);
    }
  }, [search, vStatus, token]);

  useEffect(() => {
    load();
  }, [load]);

  async function exportCsv() {
    try {
      const res = await fetch(`${API_URL}/api/exports/receipts.csv`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "proofvend_receipts.csv";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e.message);
    }
  }

  return (
    <OperatorShell
      title="Receipt Management"
      subtitle="Immutable digital service receipts with SHA-256 integrity hashes and CSV export."
      actions={
        <button onClick={exportCsv} className="btn-primary py-1.5 text-xs">
          <Download className="h-3.5 w-3.5" /> Export CSV
        </button>
      }
    >
      <div className="glass flex flex-wrap gap-3 p-4">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search receipt number, tx ref, machine…"
            className="input-field pl-9 text-xs"
          />
        </div>
        <select value={vStatus} onChange={(e) => setVStatus(e.target.value)} className="input-field w-auto text-xs">
          <option value="ALL">All Verification States</option>
          <option value="VERIFIED">VERIFIED (Physical)</option>
          <option value="SIMULATED">SIMULATED</option>
          <option value="PARTIAL">PARTIAL</option>
          <option value="FAILED">FAILED</option>
          <option value="UNVERIFIED">UNVERIFIED</option>
        </select>
      </div>

      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}

      <div className="glass overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-5 py-3">Receipt #</th>
                <th className="px-4 py-3">Machine</th>
                <th className="px-4 py-3">Verification</th>
                <th className="px-4 py-3 text-right">Delivered</th>
                <th className="px-4 py-3 text-right">Charge</th>
                <th className="px-4 py-3 text-right">Refund</th>
                <th className="px-5 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] font-mono">
              {receipts.map((r) => (
                <tr key={r.id} className="hover:bg-white/[0.03]">
                  <td className="px-5 py-3 text-white">{r.receipt_number}</td>
                  <td className="px-4 py-3 text-cyan-300">{r.machine_code}</td>
                  <td className="px-4 py-3">
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                        r.verification_status === "VERIFIED"
                          ? "bg-emerald-500/15 text-emerald-200"
                          : r.verification_status === "SIMULATED"
                          ? "bg-amber-500/15 text-amber-200"
                          : "bg-rose-500/15 text-rose-200"
                      }`}
                    >
                      {r.verification_status}
                    </span>
                  </td>
                  <td className="px-4 py-3 text-right text-slate-200">{r.delivered_litres} L</td>
                  <td className="px-4 py-3 text-right text-emerald-300">{formatINR(r.actual_charge)}</td>
                  <td className="px-4 py-3 text-right text-amber-200">
                    {formatINR(r.refund_amount)} ({r.refund_status})
                  </td>
                  <td className="px-5 py-3 text-right">
                    <div className="inline-flex gap-3">
                      <Link href={`/verify/${r.receipt_number}`} className="inline-flex items-center gap-1 text-emerald-300 hover:underline">
                        <ShieldCheck className="h-3.5 w-3.5" /> Verify
                      </Link>
                      <Link href={`/receipts/${r.transaction_id}`} className="text-cyan-300 hover:underline">
                        Detail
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
