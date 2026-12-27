"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { CheckCircle2 } from "lucide-react";

function SuccessInner() {
  const sp = useSearchParams();
  const txId = sp.get("tx");
  const ref = sp.get("ref");
  return (
    <div className="mx-auto max-w-lg py-12">
      <div className="glass space-y-4 border-emerald-400/35 p-8 text-center">
        <CheckCircle2 className="mx-auto h-12 w-12 text-emerald-300" />
        <h1 className="font-display text-2xl font-bold text-white">
          Payment Verification Recorded
        </h1>
        <p className="text-xs leading-relaxed text-slate-300">
          {ref ? `Reference: ${ref}. ` : ""}
          Final charge and any refund due will be computed strictly on the backend once
          authenticated sensor delivery telemetry is finalized.
        </p>
        <div className="flex flex-wrap justify-center gap-3 pt-2">
          {txId && (
            <Link href={`/receipts/${txId}`} className="btn-primary text-xs">
              View Receipt & Billing
            </Link>
          )}
          <Link href="/payments" className="btn-secondary text-xs">
            Payment History
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function PaymentSuccessPage() {
  return (
    <Suspense fallback={<div className="p-10 text-center text-sm text-slate-400">Loading…</div>}>
      <SuccessInner />
    </Suspense>
  );
}
