"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CreditCard, Loader2, ShieldAlert, ShieldCheck, XCircle } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch, formatINR } from "@/lib/api";

function CheckoutContent() {
  const params = useParams<{ txId: string }>();
  const txId = params?.txId || "";
  const router = useRouter();
  const { token } = useAuth();

  const [orderData, setOrderData] = useState<any | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!token || !txId) return;
    setLoading(true);
    apiFetch("/api/payments/orders", {
      method: "POST",
      token,
      body: JSON.stringify({ transaction_id: txId, currency: "INR" }),
    })
      .then(setOrderData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [token, txId]);

  async function handleCancel() {
    if (!orderData?.payment?.gateway_order_id || !token) return;
    setBusy(true);
    try {
      await apiFetch(
        `/api/payments/orders/${encodeURIComponent(orderData.payment.gateway_order_id)}/cancel?reason=Customer%20cancelled`,
        { method: "POST", token }
      );
      router.push(`/payments/failure?tx=${txId}&reason=cancelled`);
    } catch (e: any) {
      setError(e.message);
      setBusy(false);
    }
  }

  if (loading) {
    return (
      <div className="flex min-h-[45vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Creating secure server-side payment order…
      </div>
    );
  }

  const pay = orderData?.payment;
  const hasRazorpayKey = Boolean(orderData?.checkout?.key_id);

  return (
    <div className="mx-auto max-w-xl space-y-6 py-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
          Phase 5 · Razorpay Test Mode Checkout
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">
          Secure Payment Checkout
        </h1>
      </div>

      {error && (
        <div className="glass border-rose-400/40 p-5 text-sm text-rose-200">{error}</div>
      )}

      {pay && (
        <div className="glass space-y-5 p-6">
          <div className="flex items-center justify-between border-b border-white/10 pb-4">
            <div>
              <div className="text-xs text-slate-400">Order Reference</div>
              <div className="font-mono text-sm font-semibold text-white">{pay.gateway_order_id}</div>
            </div>
            <div className="text-right">
              <div className="text-xs text-slate-400">Amount Due</div>
              <div className="font-display text-2xl font-bold text-cyan-300">
                {formatINR(pay.amount)}
              </div>
            </div>
          </div>

          <div className="space-y-2 text-xs text-slate-300">
            <div className="flex justify-between">
              <span>Provider</span>
              <span className="font-mono text-white">{pay.provider}</span>
            </div>
            <div className="flex justify-between">
              <span>Payment Status</span>
              <span className="font-mono text-amber-200">{pay.status}</span>
            </div>
            <div className="flex justify-between">
              <span>Signature Verified</span>
              <span className="font-mono">{pay.signature_verified ? "YES" : "PENDING"}</span>
            </div>
          </div>

          {!hasRazorpayKey ? (
            <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-4 text-xs leading-relaxed text-amber-100">
              <ShieldAlert className="mr-1 inline h-4 w-4 text-amber-300" />
              <strong>Razorpay Test Keys Not Configured:</strong> Configure{" "}
              <code className="font-mono">RAZORPAY_KEY_ID</code> and{" "}
              <code className="font-mono">RAZORPAY_KEY_SECRET</code> in{" "}
              <code className="font-mono">backend/.env</code> to open live Razorpay Test Mode Checkout.
              No fake payment confirmation will be fabricated.
            </div>
          ) : (
            <div className="rounded-xl border border-emerald-400/35 bg-emerald-500/10 p-4 text-xs text-emerald-100">
              <ShieldCheck className="mr-1 inline h-4 w-4 text-emerald-300" />
              Razorpay Test Mode ready. Load <code className="font-mono">checkout.razorpay.com/v1/checkout.js</code>{" "}
              with Order ID <code className="font-mono">{pay.gateway_order_id}</code> and verify strictly via{" "}
              <code className="font-mono">POST /api/payments/verify</code>.
            </div>
          )}

          <div className="flex flex-wrap gap-3">
            <button disabled={!hasRazorpayKey || busy} className="btn-primary flex-1 py-2.5 text-xs">
              <CreditCard className="h-4 w-4" />
              {hasRazorpayKey ? "Open Razorpay Test Checkout" : "Razorpay Keys Required"}
            </button>
            <button
              onClick={handleCancel}
              disabled={busy}
              className="btn-secondary border-rose-400/35 text-xs text-rose-200"
            >
              <XCircle className="h-4 w-4" /> Cancel Order
            </button>
          </div>
          <Link href="/payments" className="block text-center text-xs text-cyan-300 hover:underline">
            View Payment & Refund History →
          </Link>
        </div>
      )}
    </div>
  );
}

export default function CheckoutPage() {
  return (
    <ProtectedRoute>
      <CheckoutContent />
    </ProtectedRoute>
  );
}
