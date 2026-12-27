"use client";

import { useParams } from "next/navigation";
import Link from "next/link";
import { useEffect, useState } from "react";
import { CheckCircle2, Download, FileText, RefreshCcw } from "lucide-react";
import { API_URL, apiFetch, formatINR } from "@/lib/api";

export default function ReceiptPage() {
  const params = useParams<{ txId: string }>();
  const txId = params?.txId || "";
  const [receipt, setReceipt] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!txId) return;
    apiFetch(`/api/v2/receipts/${txId}`).then(setReceipt).catch((e) => setError(e.message));
  }, [txId]);

  if (error) {
    return <div className="glass p-8 text-center text-rose-200">{error}</div>;
  }
  if (!receipt) {
    return <div className="glass p-8 text-center text-slate-300">Loading digital receipt…</div>;
  }

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
            Module 07 · Digital Service Receipt
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold text-white">
            {receipt.receipt_number}
          </h1>
        </div>
        <a
          href={`${API_URL}/api/v2/receipts/${txId}/pdf`}
          target="_blank"
          rel="noopener noreferrer"
          className="btn-primary"
        >
          <Download className="h-4 w-4" />
          Download PDF
        </a>
      </div>

      <div className="glass space-y-4 p-6">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-white/10 pb-4">
          <div className="flex items-center gap-2 text-emerald-300">
            <CheckCircle2 className="h-5 w-5" />
            <span className="font-semibold">
              {receipt.sensor_verified ? "Sensor Verified Billing" : "Unverified"}
            </span>
          </div>
          <span
            className={`rounded-full px-3 py-1 text-[11px] font-semibold uppercase ${
              receipt.is_simulated
                ? "bg-amber-500/15 text-amber-200"
                : "bg-emerald-500/15 text-emerald-200"
            }`}
          >
            {receipt.sensor_source}
          </span>
        </div>

        <div className="grid gap-3 text-sm sm:grid-cols-2">
          {[
            ["Transaction ID", receipt.transaction_id],
            ["Reference Code", receipt.reference_code],
            ["Machine Code", receipt.machine_code],
            ["Issued At", new Date(receipt.issued_at).toLocaleString("en-IN")],
            ["Requested Quantity", `${receipt.requested_litres} L`],
            ["Delivered Quantity", `${receipt.delivered_litres} L`],
            ["Amount Paid", formatINR(receipt.amount_paid)],
            ["Actual Charge", formatINR(receipt.actual_charge)],
            ["Refund Due / Amount", formatINR(receipt.refund_amount)],
            ["Refund Processed", formatINR(receipt.refund_processed)],
            ["Refund Status", receipt.refund_status],
            ["Fault Summary", receipt.fault_summary || "None reported"],
          ].map(([k, v]) => (
            <div key={k} className="rounded-xl border border-white/[0.06] bg-slate-950/50 p-3">
              <div className="text-[11px] uppercase tracking-wider text-slate-400">{k}</div>
              <div className="mt-1 break-all font-mono text-xs font-semibold text-white">{v}</div>
            </div>
          ))}
        </div>

        <div className="flex flex-wrap justify-between gap-3 border-t border-white/10 pt-4 text-xs">
          <Link href="/history" className="btn-secondary">
            <FileText className="h-3.5 w-3.5" /> View History
          </Link>
          <Link href="/scan" className="btn-secondary">
            <RefreshCcw className="h-3.5 w-3.5" /> New Purchase
          </Link>
        </div>
      </div>
    </div>
  );
}
