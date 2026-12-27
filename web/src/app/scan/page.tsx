"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  QrCode,
  Search,
  WifiOff,
} from "lucide-react";
import { QrCameraScanner } from "@/components/QrCameraScanner";
import { API_URL, apiFetch } from "@/lib/api";
import { parseProofVendQrPayload } from "@/lib/qr";

export default function ScanPage() {
  const router = useRouter();
  const [machines, setMachines] = useState<any[]>([]);
  const [manualInput, setManualInput] = useState("");
  const [checking, setChecking] = useState(false);
  const [result, setResult] = useState<any | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<any[]>("/api/machines").then(setMachines).catch(() => {});
  }, []);

  async function verifyRawPayload(raw: string) {
    setError(null);
    setResult(null);

    const parsed = parseProofVendQrPayload(raw);
    if (!parsed.valid || !parsed.token) {
      setError(parsed.error || "Invalid QR payload.");
      return;
    }

    setChecking(true);
    try {
      const verification = await apiFetch(
        `/api/v2/qr/verify/${encodeURIComponent(parsed.token)}`
      );
      setResult(verification);
    } catch (err: any) {
      setError(err.message || "QR verification failed — machine not registered.");
    } finally {
      setChecking(false);
    }
  }

  return (
    <div className="space-y-8">
      <div>
        <p className="font-mono text-xs uppercase tracking-[0.2em] text-cyan-300">
          Module 03 · Smart QR Access
        </p>
        <h1 className="mt-1 font-display text-3xl font-bold text-white">
          Scan or Verify Machine QR
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Every QR code is verified strictly server-side against registered ProofVend machines. Offline, active, disabled, or fault-locked kiosks cannot be activated.
        </p>
      </div>

      <div className="grid gap-6 lg:grid-cols-12">
        {/* Camera Scanner */}
        <div className="glass p-6 lg:col-span-6">
          <h2 className="mb-3 font-display text-base font-semibold text-white">
            1. Camera QR Scanner
          </h2>
          <QrCameraScanner
            onScanSuccess={(rawText) => {
              setManualInput(rawText);
              verifyRawPayload(rawText);
            }}
          />
        </div>

        {/* Manual Entry Fallback */}
        <div className="glass flex flex-col justify-between space-y-5 p-6 lg:col-span-6">
          <div className="space-y-3">
            <h2 className="font-display text-base font-semibold text-white">
              2. Manual Machine ID / QR Token Fallback
            </h2>
            <p className="text-xs text-slate-400">
              Enter a registered machine code (e.g. <code className="font-mono text-cyan-200">PV-M01</code>),
              QR token (<code className="font-mono text-cyan-200">QR-PV-M01-SIM</code>), or paste a machine QR URL.
            </p>
            <div className="flex flex-col gap-2.5 sm:flex-row">
              <div className="relative flex-1">
                <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
                <input
                  value={manualInput}
                  onChange={(e) => setManualInput(e.target.value)}
                  placeholder="PV-M01 or QR-PV-M01-SIM"
                  className="input-field pl-9 font-mono"
                />
              </div>
              <button
                onClick={() => verifyRawPayload(manualInput)}
                disabled={checking}
                className="btn-primary shrink-0"
              >
                {checking ? <Loader2 className="h-4 w-4 animate-spin" /> : <QrCode className="h-4 w-4" />}
                Verify
              </button>
            </div>

            {error && (
              <div className="flex items-start gap-2 rounded-xl border border-rose-400/40 bg-rose-500/10 p-3.5 text-xs text-rose-200">
                <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            {result && (
              <div
                className={`space-y-3 rounded-xl border p-4 text-xs ${
                  result.accessible
                    ? "border-emerald-400/40 bg-emerald-500/10 text-emerald-100"
                    : "border-amber-400/40 bg-amber-500/10 text-amber-100"
                }`}
              >
                <div className="flex items-start gap-2.5">
                  {result.accessible ? (
                    <CheckCircle2 className="mt-0.5 h-5 w-5 shrink-0 text-emerald-300" />
                  ) : result.reason === "OFFLINE" ? (
                    <WifiOff className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
                  ) : (
                    <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-amber-300" />
                  )}
                  <div>
                    <div className="font-semibold uppercase tracking-wide">
                      {result.accessible ? "Verified — Ready" : `Unavailable: ${result.reason}`}
                    </div>
                    <p className="mt-0.5 opacity-90">{result.message}</p>
                    <p className="mt-1 font-mono text-[11px] opacity-80">
                      {result.machine?.machine_code} · {result.machine?.location}
                    </p>
                  </div>
                </div>
                {result.accessible && (
                  <button
                    onClick={() => router.push(`/machines/${result.machine.machine_code}`)}
                    className="btn-primary w-full py-2 text-xs"
                  >
                    Open Machine & Select Quantity →
                  </button>
                )}
              </div>
            )}
          </div>

          <div className="rounded-xl border border-white/[0.08] bg-slate-950/60 p-3 text-[11px] text-slate-400">
            Security: Unregistered or tampered QR codes are rejected by FastAPI (<code className="font-mono">404</code>).
            Arbitrary machine activation is never allowed.
          </div>
        </div>
      </div>

      {/* Registered Machine QR Stickers (Server-Generated PNGs) */}
      <div className="space-y-3">
        <h2 className="font-display text-lg font-semibold text-white">
          Registered Machine QR Codes (Test Gallery)
        </h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {machines.map((m) => (
            <div key={m.id} className="glass flex flex-col items-center p-5 text-center">
              <img
                src={`${API_URL}/api/v2/machines/${m.machine_code}/qr.png`}
                alt={`QR for ${m.machine_code}`}
                className="h-36 w-36 rounded-xl border border-white/15 bg-white p-2"
              />
              <div className="mt-3 font-mono text-xs text-cyan-300">{m.machine_code}</div>
              <div className="mt-0.5 font-display text-sm font-semibold text-white">{m.name}</div>
              <div className="mt-0.5 text-[11px] text-slate-400">Status: {m.status}</div>
              <div className="mt-3 flex gap-2">
                <button
                  onClick={() => verifyRawPayload(m.qr_token)}
                  className="btn-secondary py-1.5 text-xs"
                >
                  Verify QR
                </button>
                <Link href={`/machines/${m.machine_code}`} className="btn-primary py-1.5 text-xs">
                  Details
                </Link>
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
