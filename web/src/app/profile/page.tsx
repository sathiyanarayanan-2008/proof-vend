"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { CheckCircle2, Loader2, LogOut, Save, User } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { ProtectedRoute } from "@/components/ProtectedRoute";
import { apiFetch } from "@/lib/api";

function ProfileContent() {
  const router = useRouter();
  const { profile, user, token, refreshProfile, signOut } = useAuth();
  const [fullName, setFullName] = useState("");
  const [phone, setPhone] = useState("");
  const [saving, setSaving] = useState(false);
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setFullName(profile?.full_name || "");
    setPhone(profile?.phone || "");
  }, [profile]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setSaving(true);
    setSavedMsg(null);
    setError(null);
    try {
      await apiFetch("/api/auth/me", {
        method: "PATCH",
        token,
        body: JSON.stringify({ full_name: fullName, phone }),
      });
      await refreshProfile();
      setSavedMsg("Profile updated successfully.");
    } catch (err: any) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  }

  async function handleLogout() {
    await signOut();
    router.push("/");
  }

  return (
    <div className="mx-auto max-w-2xl space-y-6">
      <div>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
          Account Settings
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">Customer Profile</h1>
      </div>

      <div className="glass space-y-5 p-6">
        <div className="flex items-center gap-4 border-b border-white/10 pb-5">
          <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-gradient-to-br from-cyan-400/25 to-violet-500/25 ring-1 ring-cyan-400/35">
            <User className="h-7 w-7 text-cyan-200" />
          </div>
          <div>
            <div className="font-display text-lg font-semibold text-white">
              {profile?.full_name || user?.email}
            </div>
            <div className="font-mono text-xs text-slate-400">{profile?.email || user?.email}</div>
            <span className="mt-1 inline-block rounded-full bg-cyan-400/15 px-2.5 py-0.5 font-mono text-[10px] font-semibold text-cyan-200">
              ROLE: {profile?.role || "CUSTOMER"} (Server-Verified)
            </span>
          </div>
        </div>

        {savedMsg && (
          <div className="flex items-center gap-2 rounded-xl border border-emerald-400/35 bg-emerald-500/10 p-3 text-xs text-emerald-200">
            <CheckCircle2 className="h-4 w-4" /> {savedMsg}
          </div>
        )}
        {error && (
          <div className="rounded-xl border border-rose-400/35 bg-rose-500/10 p-3 text-xs text-rose-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSave} className="space-y-4">
          <div>
            <label className="text-xs font-medium text-slate-300">Full Name</label>
            <input
              type="text"
              required
              minLength={2}
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              className="input-field mt-1"
            />
          </div>
          <div>
            <label className="text-xs font-medium text-slate-300">Phone Number</label>
            <input
              type="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="+91 98765 43210"
              className="input-field mt-1"
            />
          </div>
          <div className="rounded-xl border border-white/[0.06] bg-slate-950/50 p-3 font-mono text-[11px] text-slate-400">
            Account ID: {profile?.id || "—"} · Email and role cannot be modified by customers.
          </div>
          <div className="flex flex-wrap justify-between gap-3 pt-2">
            <button type="submit" disabled={saving} className="btn-primary">
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              Save Changes
            </button>
            <button
              type="button"
              onClick={handleLogout}
              className="btn-secondary border-rose-400/35 text-rose-200 hover:bg-rose-500/15"
            >
              <LogOut className="h-4 w-4" /> Logout
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function CustomerProfilePage() {
  return (
    <ProtectedRoute>
      <ProfileContent />
    </ProtectedRoute>
  );
}
