"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  BarChart3,
  Cpu,
  CreditCard,
  Download,
  FileCheck2,
  ListChecks,
  LogOut,
  Radio,
  ShieldAlert,
  Wifi,
  WifiOff,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

const OPERATOR_TABS = [
  { href: "/operator", label: "Command Centre", icon: Activity, exact: true },
  { href: "/operator/machines", label: "Machines", icon: Cpu },
  { href: "/operator/iot", label: "Live IoT", icon: Radio },
  { href: "/operator/transactions", label: "Transactions", icon: ListChecks },
  { href: "/operator/payments", label: "Payments & Refunds", icon: CreditCard },
  { href: "/operator/analytics", label: "Analytics", icon: BarChart3 },
  { href: "/operator/faults", label: "Fault Alerts", icon: ShieldAlert },
  { href: "/operator/receipts", label: "Receipts", icon: FileCheck2 },
  { href: "/operator/exports", label: "Exports", icon: Download },
];

export function OperatorShell({
  children,
  wsConnected = false,
  title,
  subtitle,
  actions,
}: {
  children: React.ReactNode;
  wsConnected?: boolean;
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}) {
  const pathname = usePathname();
  const router = useRouter();
  const { user, profile, supabaseReady, signOut } = useAuth();

  const isRoleBlocked = Boolean(
    user && profile && !["OPERATOR", "ADMIN"].includes(profile.role)
  );

  async function handleLogout() {
    await signOut();
    router.push("/operator/login");
  }

  return (
    <div className="space-y-6">
      {/* Command Centre Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[11px] uppercase tracking-[0.22em] text-violet-300">
            ProofVend 2.0 · Industrial IoT Command Centre
          </p>
          <h1 className="mt-1 font-display text-3xl font-bold tracking-tight text-white">
            {title}
          </h1>
          {subtitle && <p className="mt-1 text-xs text-slate-400">{subtitle}</p>}
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-3 py-1 font-mono text-[11px] ${
              wsConnected
                ? "border-emerald-400/35 bg-emerald-500/10 text-emerald-200"
                : "border-rose-400/30 bg-rose-500/10 text-rose-200"
            }`}
          >
            {wsConnected ? <Wifi className="h-3 w-3" /> : <WifiOff className="h-3 w-3" />}
            {wsConnected ? "Live WS" : "WS Offline"}
          </span>
          {actions}
          {user && (
            <button onClick={handleLogout} className="btn-secondary py-1.5 text-xs">
              <LogOut className="h-3.5 w-3.5" /> Logout
            </button>
          )}
        </div>
      </div>

      {/* Sub-Navigation Pills */}
      <nav className="flex gap-1.5 overflow-x-auto rounded-2xl border border-white/[0.08] bg-slate-950/60 p-1.5 backdrop-blur-xl">
        {OPERATOR_TABS.map(({ href, label, icon: Icon, exact }) => {
          const active = exact ? pathname === href : pathname?.startsWith(href);
          return (
            <Link
              key={href}
              href={href}
              className={`flex shrink-0 items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-medium transition ${
                active
                  ? "bg-gradient-to-r from-cyan-400/20 to-violet-500/20 text-cyan-200 ring-1 ring-cyan-400/35"
                  : "text-slate-400 hover:bg-white/[0.05] hover:text-white"
              }`}
            >
              <Icon className="h-3.5 w-3.5" />
              {label}
            </Link>
          );
        })}
      </nav>

      {/* Honest Auth Mode / Unauthorized Banner */}
      {!supabaseReady && !user && (
        <div className="rounded-xl border border-amber-400/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-100">
          <strong>Development Fallback Active:</strong> Supabase Auth keys are not configured in{" "}
          <code className="font-mono">web/.env.local</code>. Backend{" "}
          <code className="font-mono">AUTH_DEV_MODE=true</code> serves operator routes for local testing only; set{" "}
          <code className="font-mono">AUTH_DEV_MODE=false</code> in production.
        </div>
      )}

      {isRoleBlocked ? (
        <div className="glass space-y-3 border-rose-400/40 p-10 text-center">
          <ShieldAlert className="mx-auto h-10 w-10 text-rose-300" />
          <h2 className="font-display text-xl font-bold text-white">Unauthorized Access</h2>
          <p className="text-sm text-slate-300">
            Your account ({profile?.email}) has role <code className="font-mono">{profile?.role}</code>.
            Operator or Admin role in <code className="font-mono">app_metadata.role</code> is required.
          </p>
          <button onClick={handleLogout} className="btn-secondary text-xs">
            Sign in with Operator Account
          </button>
        </div>
      ) : (
        children
      )}
    </div>
  );
}
