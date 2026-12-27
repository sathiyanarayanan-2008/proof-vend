"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { ShieldCheck } from "lucide-react";
import { isSupabaseConfigured, supabase } from "@/lib/supabase";

export default function OperatorLoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    if (!supabase) {
      setError("Supabase Auth env vars are not set. You can use local dev mode below.");
      return;
    }
    setLoading(true);
    setError(null);
    const { error: authErr } = await supabase.auth.signInWithPassword({ email, password });
    setLoading(false);
    if (authErr) {
      setError(authErr.message);
      return;
    }
    router.push("/operator");
  }

  return (
    <div className="mx-auto max-w-md py-10">
      <div className="glass space-y-5 p-7">
        <div className="flex items-center gap-2.5">
          <ShieldCheck className="h-6 w-6 text-emerald-300" />
          <h1 className="font-display text-2xl font-bold text-white">Operator Login</h1>
        </div>
        <p className="text-xs leading-relaxed text-slate-400">
          Protected via Supabase Auth JWT. Backend checks{" "}
          <code className="font-mono text-cyan-200">app_metadata.role</code> (never user_metadata).
        </p>

        {!isSupabaseConfigured && (
          <div className="rounded-xl border border-amber-400/30 bg-amber-500/10 p-3 text-xs text-amber-100">
            <strong>Local Dev Mode:</strong> Supabase keys are unset in{" "}
            <code className="font-mono">web/.env.local</code>. Backend{" "}
            <code className="font-mono">AUTH_DEV_MODE=true</code> allows local console inspection.
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleLogin} className="space-y-3">
          <input
            type="email"
            required
            placeholder="operator@domain.com"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            className="input-field"
          />
          <input
            type="password"
            required
            placeholder="Password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="input-field"
          />
          <button type="submit" disabled={loading || !isSupabaseConfigured} className="btn-primary w-full">
            {loading ? "Signing in…" : "Sign In with Supabase Auth"}
          </button>
        </form>

        <button onClick={() => router.push("/operator")} className="btn-secondary w-full text-xs">
          Continue to Operator Console (Dev Fallback)
        </button>
      </div>
    </div>
  );
}
