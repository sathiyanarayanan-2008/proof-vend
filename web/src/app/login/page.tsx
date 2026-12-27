"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { Loader2, LogIn, ShieldAlert } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

export default function CustomerLoginPage() {
  const router = useRouter();
  const { signIn, supabaseReady } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    const { error: authErr } = await signIn(email, password);
    setBusy(false);
    if (authErr) {
      setError(authErr);
      return;
    }
    router.push("/dashboard");
  }

  return (
    <div className="mx-auto max-w-md py-10">
      <div className="glass space-y-5 p-7">
        <div className="space-y-1">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
            Customer Access
          </p>
          <h1 className="font-display text-2xl font-bold text-white">Sign In</h1>
          <p className="text-xs text-slate-400">
            Sign in with your Supabase Auth account to access your dashboard, history, and receipts.
          </p>
        </div>

        {!supabaseReady && (
          <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-xs leading-relaxed text-amber-100">
            <ShieldAlert className="mr-1 inline h-4 w-4 text-amber-300" />
            <strong>Supabase Auth not configured:</strong> Set{" "}
            <code className="font-mono">NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
            <code className="font-mono">NEXT_PUBLIC_SUPABASE_ANON_KEY</code> in{" "}
            <code className="font-mono">web/.env.local</code>. Real authentication cannot proceed without them.
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          <div>
            <label className="text-xs font-medium text-slate-300">Email</label>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="input-field mt-1"
            />
          </div>
          <div>
            <label className="text-xs font-medium text-slate-300">Password</label>
            <input
              type="password"
              required
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••"
              className="input-field mt-1"
            />
          </div>
          <button type="submit" disabled={busy || !supabaseReady} className="btn-primary w-full py-2.5">
            {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <LogIn className="h-4 w-4" />}
            Sign In
          </button>
        </form>

        <p className="text-center text-xs text-slate-400">
          Don&apos;t have an account?{" "}
          <Link href="/register" className="font-medium text-cyan-300 hover:underline">
            Create one
          </Link>
        </p>
      </div>
    </div>
  );
}
