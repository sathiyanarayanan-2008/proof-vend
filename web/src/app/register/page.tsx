"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { CheckCircle2, Loader2, ShieldAlert, UserPlus } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

export default function CustomerRegisterPage() {
  const router = useRouter();
  const { signUp, supabaseReady } = useAuth();
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmationSent, setConfirmationSent] = useState(false);

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (password.length < 8) {
      setError("Password must be at least 8 characters long.");
      return;
    }
    setBusy(true);
    const { error: authErr, needsConfirmation } = await signUp(email, password, fullName, phone);
    setBusy(false);
    if (authErr) {
      setError(authErr);
      return;
    }
    if (needsConfirmation) {
      setConfirmationSent(true);
    } else {
      router.push("/dashboard");
    }
  }

  return (
    <div className="mx-auto max-w-md py-10">
      <div className="glass space-y-5 p-7">
        <div className="space-y-1">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-violet-300">
            New Customer Account
          </p>
          <h1 className="font-display text-2xl font-bold text-white">Create Account</h1>
          <p className="text-xs text-slate-400">
            Every signup starts with the CUSTOMER role verified server-side via Supabase Auth.
          </p>
        </div>

        {!supabaseReady && (
          <div className="rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-xs leading-relaxed text-amber-100">
            <ShieldAlert className="mr-1 inline h-4 w-4 text-amber-300" />
            <strong>Supabase Auth not configured:</strong> Add your Supabase URL and Anon Key in{" "}
            <code className="font-mono">web/.env.local</code> to enable live registration.
          </div>
        )}

        {confirmationSent ? (
          <div className="space-y-3 rounded-xl border border-emerald-400/35 bg-emerald-500/10 p-4 text-xs text-emerald-100">
            <div className="flex items-center gap-2 font-semibold text-emerald-200">
              <CheckCircle2 className="h-4 w-4" /> Check your email
            </div>
            <p>
              Supabase sent a confirmation link to <strong>{email}</strong>. Verify your email, then sign in.
            </p>
            <Link href="/login" className="btn-primary w-full py-2 text-xs">
              Go to Sign In
            </Link>
          </div>
        ) : (
          <form onSubmit={handleSubmit} className="space-y-3.5">
            {error && (
              <div className="rounded-xl border border-rose-400/40 bg-rose-500/10 p-3 text-xs text-rose-200">
                {error}
              </div>
            )}
            <div>
              <label className="text-xs font-medium text-slate-300">Full Name</label>
              <input
                type="text"
                required
                minLength={2}
                value={fullName}
                onChange={(e) => setFullName(e.target.value)}
                placeholder="Aarav Mehta"
                className="input-field mt-1"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-300">Phone (optional)</label>
              <input
                type="tel"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+91 98765 43210"
                className="input-field mt-1"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-300">Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="input-field mt-1"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-slate-300">Password (min 8 chars)</label>
              <input
                type="password"
                required
                minLength={8}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="input-field mt-1"
              />
            </div>
            <button type="submit" disabled={busy || !supabaseReady} className="btn-primary w-full py-2.5">
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <UserPlus className="h-4 w-4" />}
              Register Account
            </button>
          </form>
        )}

        <p className="text-center text-xs text-slate-400">
          Already registered?{" "}
          <Link href="/login" className="font-medium text-cyan-300 hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
