"use client";

import Link from "next/link";
import { Loader2, Lock, ShieldAlert } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

export function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { loading, user, supabaseReady } = useAuth();

  if (loading) {
    return (
      <div className="flex min-h-[50vh] items-center justify-center text-sm text-slate-300">
        <Loader2 className="mr-2 h-5 w-5 animate-spin text-cyan-300" />
        Verifying session…
      </div>
    );
  }

  if (!user) {
    return (
      <div className="mx-auto max-w-lg py-12">
        <div className="glass space-y-4 p-8 text-center">
          <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-cyan-400/15 ring-1 ring-cyan-400/35">
            <Lock className="h-6 w-6 text-cyan-300" />
          </div>
          <h2 className="font-display text-2xl font-bold text-white">
            Sign In Required
          </h2>
          <p className="text-sm leading-relaxed text-slate-400">
            This page contains protected customer records and requires a verified
            Supabase Auth session.
          </p>
          {!supabaseReady && (
            <div className="rounded-xl border border-amber-400/30 bg-amber-500/10 p-3 text-left text-xs text-amber-100">
              <ShieldAlert className="mr-1 inline h-4 w-4 text-amber-300" />
              Supabase Auth is not configured yet in <code className="font-mono">web/.env.local</code>.
              Add your <code className="font-mono">NEXT_PUBLIC_SUPABASE_URL</code> and{" "}
              <code className="font-mono">NEXT_PUBLIC_SUPABASE_ANON_KEY</code> to enable real customer login.
            </div>
          )}
          <div className="flex flex-wrap justify-center gap-3 pt-2">
            <Link href="/login" className="btn-primary">
              Sign In
            </Link>
            <Link href="/register" className="btn-secondary">
              Create Account
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return <>{children}</>;
}
