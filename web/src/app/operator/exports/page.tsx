"use client";

import { useState } from "react";
import { Download, FileSpreadsheet } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { API_URL } from "@/lib/api";

export default function OperatorExportsPage() {
  const { token } = useAuth();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function downloadCsv(path: string, filename: string) {
    setBusy(filename);
    setError(null);
    try {
      const res = await fetch(`${API_URL}${path}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error(`Export failed (${res.status})`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  const exports = [
    {
      title: "Transactions Ledger CSV",
      desc: "All transactions with customer email, machine code, mode, delivered litres, charges, refunds, and statuses.",
      path: "/api/exports/transactions.csv",
      file: "proofvend_transactions.csv",
    },
    {
      title: "Daily Revenue Analytics CSV",
      desc: "Period-grouped revenue, refund due, refund processed, and simulation vs hardware transaction counts.",
      path: "/api/exports/analytics.csv?period=daily",
      file: "proofvend_analytics_daily.csv",
    },
    {
      title: "Monthly Revenue Analytics CSV",
      desc: "Monthly roll-up report suitable for accounting reconciliation.",
      path: "/api/exports/analytics.csv?period=monthly",
      file: "proofvend_analytics_monthly.csv",
    },
    {
      title: "Machine Fleet Report CSV",
      desc: "Machine identity, connectivity, pump/sensor status, tank levels, litres delivered, revenue & open faults.",
      path: "/api/exports/machines.csv",
      file: "proofvend_machines_report.csv",
    },
  ];

  return (
    <OperatorShell
      title="Data Exports"
      subtitle="Generate real-time CSV reports streamed directly from the ProofVend backend database."
    >
      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}
      <div className="grid gap-4 md:grid-cols-2">
        {exports.map((ex) => (
          <div key={ex.file} className="glass flex flex-col justify-between gap-4 p-6">
            <div className="space-y-2">
              <div className="flex items-center gap-2 text-cyan-300">
                <FileSpreadsheet className="h-5 w-5" />
                <h2 className="font-display text-base font-semibold text-white">{ex.title}</h2>
              </div>
              <p className="text-xs leading-relaxed text-slate-400">{ex.desc}</p>
            </div>
            <button
              disabled={busy === ex.file}
              onClick={() => downloadCsv(ex.path, ex.file)}
              className="btn-primary w-full py-2.5 text-xs"
            >
              <Download className="h-4 w-4" />
              {busy === ex.file ? "Preparing CSV…" : `Download ${ex.file}`}
            </button>
          </div>
        ))}
      </div>
    </OperatorShell>
  );
}
