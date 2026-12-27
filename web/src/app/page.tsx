"use client";

import dynamic from "next/dynamic";
import Link from "next/link";
import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import {
  ArrowRight,
  CheckCircle2,
  Droplets,
  IndianRupee,
  QrCode,
  RefreshCcw,
  ShieldCheck,
  Waves,
} from "lucide-react";
import { apiFetch } from "@/lib/api";

const Dispenser3D = dynamic(
  () => import("@/components/Dispenser3D").then((m) => m.Dispenser3D),
  { ssr: false, loading: () => <div className="glass h-[410px] animate-pulse" /> }
);

export default function LandingPage() {
  const [machines, setMachines] = useState<any[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<any[]>("/api/machines")
      .then(setMachines)
      .catch((e) => setError(e.message));
  }, []);

  return (
    <div className="space-y-20 pb-12">
      {/* Hero Section */}
      <section className="grid items-center gap-10 pt-2 lg:grid-cols-12">
        <motion.div
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.55 }}
          className="space-y-6 lg:col-span-6"
        >
          <span className="inline-flex items-center gap-2 rounded-full border border-cyan-400/30 bg-cyan-400/10 px-3.5 py-1.5 text-xs font-semibold text-cyan-200">
            <Waves className="h-3.5 w-3.5 text-cyan-300" />
            Smart QR Access · Sensor-Verified Water Billing
          </span>
          <h1 className="font-display text-4xl font-bold leading-[1.06] tracking-tight text-white sm:text-5xl lg:text-6xl">
            Pay Only For What You{" "}
            <span className="bg-gradient-to-r from-cyan-300 via-sky-300 to-violet-300 bg-clip-text text-transparent">
              Actually Receive.
            </span>
          </h1>
          <p className="max-w-xl text-base leading-relaxed text-slate-300 sm:text-lg">
            Scan a registered ProofVend kiosk, pick your exact water volume at{" "}
            <span className="font-mono font-semibold text-cyan-200">₹2.00 / L</span>,
            and receive automatic refund calculations whenever delivery falls short.
          </p>
          <div className="flex flex-wrap gap-3">
            <Link href="/scan" className="btn-primary px-6 py-3">
              <QrCode className="h-4 w-4" />
              Scan Machine QR
            </Link>
            <Link href="/register" className="btn-secondary px-6 py-3">
              Get Started
              <ArrowRight className="h-4 w-4" />
            </Link>
          </div>
          <div className="flex flex-wrap gap-x-6 gap-y-2 text-xs text-slate-400">
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-emerald-300" /> Server-verified machine QR
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-cyan-300" /> Decimal ₹2.00/L billing
            </span>
            <span className="inline-flex items-center gap-1.5">
              <CheckCircle2 className="h-3.5 w-3.5 text-violet-300" /> Digital PDF receipts
            </span>
          </div>
        </motion.div>

        <motion.div
          initial={{ opacity: 0, scale: 0.96 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.65, delay: 0.1 }}
          className="lg:col-span-6"
        >
          <Dispenser3D tankPercent={74} flowRate={5.2} height={420} />
        </motion.div>
      </section>

      {/* How ProofVend Works */}
      <section className="space-y-6">
        <div className="max-w-2xl">
          <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
            How ProofVend Works
          </p>
          <h2 className="mt-1 font-display text-3xl font-bold text-white">
            Four Transparent Steps From QR To Receipt
          </h2>
        </div>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {[
            {
              step: "01",
              title: "Scan Machine QR",
              desc: "Use your mobile camera or enter the kiosk ID. Our backend verifies availability before access.",
              icon: QrCode,
            },
            {
              step: "02",
              title: "Select Volume",
              desc: "Choose 1 L, 2 L, 5 L, or a custom quantity validated against machine tank capacity.",
              icon: Droplets,
            },
            {
              step: "03",
              title: "Confirm Order",
              desc: "Review dynamic server-priced totals and confirm to create a verified transaction record.",
              icon: ShieldCheck,
            },
            {
              step: "04",
              title: "Metered Billing & Refund",
              desc: "In dispensing phases, flow pulses lock actual charges and automatically record any refund due.",
              icon: RefreshCcw,
            },
          ].map((s) => (
            <div key={s.step} className="glass p-5 transition hover:border-cyan-400/35">
              <div className="flex items-center justify-between">
                <span className="font-mono text-xs font-semibold text-cyan-300">STEP {s.step}</span>
                <s.icon className="h-4 w-4 text-violet-300" />
              </div>
              <h3 className="mt-3 font-display text-base font-semibold text-white">{s.title}</h3>
              <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{s.desc}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Transparent Billing Explanation */}
      <section className="glass grid gap-8 p-8 lg:grid-cols-12 lg:items-center">
        <div className="space-y-3 lg:col-span-7">
          <div className="inline-flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-emerald-300">
            <IndianRupee className="h-4 w-4" /> Transparent Billing Guarantee
          </div>
          <h2 className="font-display text-2xl font-bold text-white sm:text-3xl">
            Exact Decimal Arithmetic. Zero Hidden Charges.
          </h2>
          <p className="text-sm leading-relaxed text-slate-300">
            ProofVend never trusts client-submitted pricing or quantities. Every order computes
            estimated pricing server-side from the registered machine&apos;s rate (default{" "}
            <span className="font-mono text-cyan-200">₹2.00 per litre</span>).
          </p>
        </div>
        <div className="space-y-2.5 rounded-2xl border border-white/10 bg-slate-950/75 p-5 font-mono text-xs lg:col-span-5">
          <div className="flex justify-between text-slate-400">
            <span>Formula</span>
            <span className="text-cyan-300">Server-Enforced</span>
          </div>
          <div className="border-t border-white/10 pt-2 text-slate-200">
            estimated = requested_L × ₹2.00
          </div>
          <div className="text-emerald-300">
            actual_charge = min(delivered_L × ₹2.00, paid)
          </div>
          <div className="text-amber-200">
            refund_due = paid − actual_charge
          </div>
        </div>
      </section>

      {/* Live Registered Machines Preview */}
      <section className="space-y-4">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-2xl font-bold text-white">
            Registered Vending Machines
          </h2>
          <Link href="/scan" className="text-xs font-medium text-cyan-300 hover:underline">
            Open QR Scanner →
          </Link>
        </div>
        {error ? (
          <div className="glass border-rose-400/35 p-4 text-sm text-rose-200">
            Unable to load machines from backend: {error}
          </div>
        ) : (
          <div className="grid gap-4 md:grid-cols-3">
            {machines.map((m) => (
              <Link
                key={m.id}
                href={`/machines/${m.machine_code}`}
                className="glass group block p-5 transition hover:border-cyan-400/40"
              >
                <div className="flex items-center justify-between">
                  <span className="font-mono text-xs text-cyan-300">{m.machine_code}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[10px] font-semibold uppercase ${
                      m.status === "AVAILABLE"
                        ? "bg-emerald-500/15 text-emerald-200"
                        : "bg-amber-500/15 text-amber-200"
                    }`}
                  >
                    {m.status}
                  </span>
                </div>
                <h3 className="mt-2 font-display text-base font-semibold text-white">{m.name}</h3>
                <p className="text-xs text-slate-400">{m.location}</p>
                <div className="mt-4 flex justify-between text-xs text-slate-300">
                  <span className="font-mono">₹{m.price_per_litre}/L</span>
                  <span className="font-medium text-cyan-300 group-hover:underline">
                    View Details →
                  </span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
