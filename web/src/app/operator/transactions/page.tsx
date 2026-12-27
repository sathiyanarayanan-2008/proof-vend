"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { Search } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { OperatorShell } from "@/components/OperatorShell";
import { apiFetch, formatINR } from "@/lib/api";

export default function OperatorTransactionsPage() {
  const { token } = useAuth();
  const [data, setData] = useState<{ total: number; items: any[] }>({ total: 0, items: [] });
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("ALL");
  const [mode, setMode] = useState("ALL");
  const [page, setPage] = useState(1);
  const pageSize = 10;
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setError(null);
      const sp = new URLSearchParams({
        page: String(page),
        page_size: String(pageSize),
        status,
        mode,
      });
      if (search.trim()) sp.set("search", search.trim());
      const res = await apiFetch(`/api/operator/transactions?${sp.toString()}`, { token });
      setData(res);
    } catch (e: any) {
      setError(e.message);
    }
  }, [page, status, mode, search, token]);

  useEffect(() => {
    load();
  }, [load]);

  const totalPages = Math.max(1, Math.ceil(data.total / pageSize));

  return (
    <OperatorShell
      title="Transaction Management"
      subtitle="Searchable, filterable, paginated ledger across all machines."
    >
      <div className="glass flex flex-wrap gap-3 p-4">
        <div className="relative min-w-[220px] flex-1">
          <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input
            value={search}
            onChange={(e) => {
              setPage(1);
              setSearch(e.target.value);
            }}
            placeholder="Search reference, machine, customer email…"
            className="input-field pl-9 text-xs"
          />
        </div>
        <select
          value={status}
          onChange={(e) => {
            setPage(1);
            setStatus(e.target.value);
          }}
          className="input-field w-auto text-xs"
        >
          <option value="ALL">All Statuses</option>
          <option value="CREATED">Created</option>
          <option value="PAID">Paid</option>
          <option value="DISPENSING">Dispensing</option>
          <option value="COMPLETED">Completed</option>
          <option value="FAULT_STOPPED">Fault Stopped</option>
          <option value="CANCELLED">Cancelled</option>
        </select>
        <select
          value={mode}
          onChange={(e) => {
            setPage(1);
            setMode(e.target.value);
          }}
          className="input-field w-auto text-xs"
        >
          <option value="ALL">All Modes</option>
          <option value="SIMULATION">Simulation</option>
          <option value="HARDWARE">Hardware</option>
        </select>
      </div>

      {error && <div className="glass border-rose-400/40 p-4 text-xs text-rose-200">{error}</div>}

      <div className="glass overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-slate-950/50 text-[10px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3">Ref & Time</th>
                <th className="px-3 py-3">Customer</th>
                <th className="px-3 py-3">Machine</th>
                <th className="px-3 py-3">Mode</th>
                <th className="px-3 py-3 text-right">Delivered / Req</th>
                <th className="px-3 py-3">Status</th>
                <th className="px-3 py-3">Pay / Refund</th>
                <th className="px-4 py-3 text-right">Receipt</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-white/[0.06] font-mono">
              {data.items.map((t) => (
                <tr key={t.id} className="hover:bg-white/[0.03]">
                  <td className="px-4 py-3">
                    <div className="text-white">{t.reference_code}</div>
                    <div className="text-[10px] text-slate-500">
                      {new Date(t.created_at).toLocaleString()}
                    </div>
                  </td>
                  <td className="px-3 py-3 font-sans text-slate-300">{t.customer_email}</td>
                  <td className="px-3 py-3 text-cyan-300">{t.machine_code}</td>
                  <td className="px-3 py-3">
                    <span className={t.is_simulated ? "text-amber-300" : "text-emerald-300"}>
                      {t.mode}
                    </span>
                  </td>
                  <td className="px-3 py-3 text-right text-slate-200">
                    {t.delivered_litres} / {t.requested_litres} L
                  </td>
                  <td className="px-3 py-3 text-violet-200">{t.status}</td>
                  <td className="px-3 py-3 text-[11px]">
                    <div className="text-emerald-300">{t.payment_status}</div>
                    <div className="text-amber-200">
                      {t.refund_status} ({formatINR(t.refund_due)})
                    </div>
                  </td>
                  <td className="px-4 py-3 text-right">
                    <Link href={`/receipts/${t.id}`} className="text-cyan-300 hover:underline">
                      Open
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <div className="flex items-center justify-between border-t border-white/10 px-5 py-3 text-xs text-slate-400">
          <span>
            Showing {data.items.length} of {data.total} · Page {page}/{totalPages}
          </span>
          <div className="flex gap-2">
            <button
              disabled={page <= 1}
              onClick={() => setPage((p) => p - 1)}
              className="btn-secondary py-1 text-xs"
            >
              Prev
            </button>
            <button
              disabled={page >= totalPages}
              onClick={() => setPage((p) => p + 1)}
              className="btn-secondary py-1 text-xs"
            >
              Next
            </button>
          </div>
        </div>
      </div>
    </OperatorShell>
  );
}
