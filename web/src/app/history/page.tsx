"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Loader2, QrCode } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch, formatINR } from "@/lib/api";

function HistoryContent() {
  const { token } = useAuth();
  const [txs, setTxs] = useState<any[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    setLoading(true);
    apiFetch<any[]>("/api/transactions", { token })
      .then(setTxs)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [token]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
            Module 08 · Protected History
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold text-white">
            Transaction History
          </h1>
          <p className="mt-1 text-xs text-slate-400">
            Showing only transactions owned by your verified account.
          </p>
        </div>
        <Link href="/scan" className="btn-primary text-xs">
          <QrCode className="h-4 w-4" /> Scan Machine
        </Link>
      </div>

      {loading ? (
        <div className="glass flex items-center justify-center p-12 text-sm text-slate-300">
          <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
          Loading your transactions…
        </div>
      ) : error ? (
        <div className="glass border-rose-400/35 p-6 text-sm text-rose-200">{error}</div>
      ) : txs.length === 0 ? (
        <div className="glass space-y-3 p-12 text-center">
          <p className="text-sm text-slate-300">You have not created any transactions yet.</p>
          <Link href="/scan" className="btn-primary text-xs">
            Scan Your First Machine
          </Link>
        </div>
      ) : (
        <div className="glass overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
                <tr>
                  <th className="px-5 py-3">Transaction ID</th>
                  <th className="px-4 py-3">Machine ID</th>
                  <th className="px-4 py-3 text-right">Requested</th>
                  <th className="px-4 py-3 text-right">Delivered</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Est / Paid</th>
                  <th className="px-4 py-3 text-right">Refund Due</th>
                  <th className="px-5 py-3 text-right">Receipt</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-white/[0.06] font-mono">
                {txs.map((t) => (
                  <tr key={t.id} className="hover:bg-white/[0.03]">
                    <td className="px-5 py-3 text-white">{t.reference_code}</td>
                    <td className="px-4 py-3 text-slate-300">{String(t.machine_id).slice(0, 8)}…</td>
                    <td className="px-4 py-3 text-right text-slate-200">{t.requested_litres} L</td>
                    <td className="px-4 py-3 text-right text-cyan-300">
                      {Number(t.delivered_litres) > 0 ? `${t.delivered_litres} L` : "Pending"}
                    </td>
                    <td className="px-4 py-3 text-violet-200">{t.status}</td>
                    <td className="px-4 py-3 text-right text-emerald-300">
                      {formatINR(Number(t.amount_paid) > 0 ? t.amount_paid : t.estimated_amount)}
                    </td>
                    <td className="px-4 py-3 text-right text-amber-200">
                      {formatINR(t.refund_due)}
                    </td>
                    <td className="px-5 py-3 text-right">
                      <Link href={`/receipts/${t.id}`} className="text-cyan-300 hover:underline">
                        Receipt →
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

export default function TransactionHistoryPage() {
  return (
    <ProtectedRoute>
      <HistoryContent />
    </ProtectedRoute>
  );
}
