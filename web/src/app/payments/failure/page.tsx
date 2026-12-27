"use client";

import Link from "next/link";
import { Suspense } from "react";
import { useSearchParams } from "next/navigation";
import { XCircle } from "lucide-react";

function FailureInner() {
  const sp = useSearchParams();
  const txId = sp.get("tx");
  const reason = sp.get("reason") || "Payment was cancelled or could not be verified.";
  return (
    <div className="mx-auto max-w-lg py-12">
      <div className="glass space-y-4 border-rose-400/35 p-8 text-center">
        <XCircle className="mx-auto h-12 w-12 text-rose-300" />
        <h1 className="font-display text-2xl font-bold text-white">
          Payment Incomplete
        </h1>
        <p className="text-xs leading-relaxed text-slate-300">
          Reason: {reason}. No water was dispensed and no verified charge was recorded.
        </p>
        <div className="flex flex-wrap justify-center gap-3 pt-2">
          {txId && (
            <Link href={`/checkout/${txId}`} className="btn-primary text-xs">
              Retry Checkout
            </Link>
          )}
          <Link href="/dashboard" className="btn-secondary text-xs">
            Back to Dashboard
          </Link>
        </div>
      </div>
    </div>
  );
}

export default function PaymentFailurePage() {
  return (
    <Suspense fallback={<div className="p-10 text-center text-sm text-slate-400">Loading…</div>}>
      <FailureInner />
    </Suspense>
  );
}
