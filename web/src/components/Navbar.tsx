"use client";

import { useState } from "react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import {
  Activity,
  Droplets,
  History,
  LayoutDashboard,
  LogIn,
  LogOut,
  Menu,
  QrCode,
  User,
  X,
} from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

const PUBLIC_LINKS = [
  { href: "/scan", label: "Scan QR", icon: QrCode },
  { href: "/operator", label: "Operator", icon: Activity },
];

const CUSTOMER_LINKS = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/scan", label: "Scan QR", icon: QrCode },
  { href: "/history", label: "History", icon: History },
  { href: "/profile", label: "Profile", icon: User },
];

export function Navbar() {
  const pathname = usePathname();
  const router = useRouter();
  const { user, signOut } = useAuth();
  const [open, setOpen] = useState(false);

  const navLinks = user ? CUSTOMER_LINKS : PUBLIC_LINKS;

  async function handleLogout() {
    await signOut();
    setOpen(false);
    router.push("/");
  }

  return (
    <header className="sticky top-0 z-40 border-b border-white/[0.08] bg-[#040918]/80 backdrop-blur-2xl">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        <Link href="/" className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-cyan-400/25 to-violet-500/25 ring-1 ring-cyan-400/40">
            <Droplets className="h-5 w-5 text-cyan-300" />
          </div>
          <div className="leading-none">
            <div className="font-display text-base font-bold tracking-tight text-white">
              PROOF<span className="text-cyan-300">VEND</span>
              <span className="ml-1.5 rounded bg-violet-500/20 px-1.5 py-0.5 font-mono text-[10px] text-violet-200">
                2.0
              </span>
            </div>
            <div className="mt-0.5 text-[10px] uppercase tracking-[0.18em] text-slate-400">
              Verified IoT Water
            </div>
          </div>
        </Link>

        {/* Desktop Nav */}
        <nav className="hidden items-center gap-1 md:flex">
          {navLinks.map(({ href, label, icon: Icon }) => {
            const active = pathname === href || pathname?.startsWith(href + "/");
            return (
              <Link
                key={href}
                href={href}
                className={`flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-sm font-medium transition ${
                  active
                    ? "bg-cyan-400/15 text-cyan-200 ring-1 ring-cyan-400/30"
                    : "text-slate-300 hover:bg-white/[0.06] hover:text-white"
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </Link>
            );
          })}
          {user ? (
            <button
              onClick={handleLogout}
              className="ml-2 inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3 py-2 text-xs font-medium text-slate-200 transition hover:border-rose-400/40 hover:text-rose-200"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          ) : (
            <div className="ml-2 flex items-center gap-2">
              <Link
                href="/login"
                className="inline-flex items-center gap-1.5 rounded-xl border border-white/15 bg-white/[0.04] px-3.5 py-2 text-xs font-medium text-slate-200 transition hover:border-cyan-400/40"
              >
                <LogIn className="h-3.5 w-3.5" />
                Sign In
              </Link>
              <Link href="/register" className="btn-primary py-2 text-xs">
                Get Started
              </Link>
            </div>
          )}
        </nav>

        {/* Mobile menu trigger */}
        <button
          onClick={() => setOpen((v) => !v)}
          className="inline-flex h-9 w-9 items-center justify-center rounded-xl border border-white/15 bg-white/5 text-slate-200 md:hidden"
          aria-label="Toggle menu"
        >
          {open ? <X className="h-5 w-5" /> : <Menu className="h-5 w-5" />}
        </button>
      </div>

      {/* Mobile Drawer */}
      {open && (
        <div className="border-t border-white/[0.08] bg-[#040918]/95 px-4 pb-4 pt-2 md:hidden">
          <div className="flex flex-col gap-1">
            {navLinks.map(({ href, label, icon: Icon }) => (
              <Link
                key={href}
                href={href}
                onClick={() => setOpen(false)}
                className="flex items-center gap-2.5 rounded-xl px-3 py-2.5 text-sm font-medium text-slate-200 hover:bg-white/5"
              >
                <Icon className="h-4 w-4 text-cyan-300" />
                {label}
              </Link>
            ))}
            <div className="mt-2 border-t border-white/10 pt-2">
              {user ? (
                <button
                  onClick={handleLogout}
                  className="flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-sm font-medium text-rose-200 hover:bg-rose-500/10"
                >
                  <LogOut className="h-4 w-4" /> Logout
                </button>
              ) : (
                <div className="grid grid-cols-2 gap-2 pt-1">
                  <Link href="/login" onClick={() => setOpen(false)} className="btn-secondary text-xs">
                    Sign In
                  </Link>
                  <Link href="/register" onClick={() => setOpen(false)} className="btn-primary text-xs">
                    Get Started
                  </Link>
                </div>
              )}
            </div>
          </div>
        </div>
      )}
    </header>
  );
}
