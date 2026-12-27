"use client";

import { useEffect, useRef, useState } from "react";
import { Camera, CameraOff, AlertCircle } from "lucide-react";

interface QrCameraScannerProps {
  onScanSuccess: (rawText: string) => void;
}

export function QrCameraScanner({ onScanSuccess }: QrCameraScannerProps) {
  const containerId = "pv-qr-reader";
  const scannerRef = useRef<any>(null);
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stopScanner = async () => {
    try {
      if (scannerRef.current) {
        const state = scannerRef.current.getState?.();
        if (state === 2) {
          await scannerRef.current.stop();
        }
        await scannerRef.current.clear?.();
        scannerRef.current = null;
      }
    } catch {
      // ignore teardown errors
    } finally {
      setActive(false);
      setStarting(false);
    }
  };

  useEffect(() => {
    return () => {
      stopScanner();
    };
  }, []);

  const startScanner = async () => {
    setError(null);
    setStarting(true);
    try {
      const { Html5Qrcode } = await import("html5-qrcode");
      const scanner = new Html5Qrcode(containerId);
      scannerRef.current = scanner;
      await scanner.start(
        { facingMode: "environment" },
        { fps: 10, qrbox: { width: 220, height: 220 } },
        async (decodedText: string) => {
          await stopScanner();
          onScanSuccess(decodedText);
        },
        () => {
          // ignore per-frame scan misses
        }
      );
      setActive(true);
    } catch (err: any) {
      setError(
        err?.message ||
          "Camera access denied or unavailable. Please allow camera permission or use manual Machine ID entry below."
      );
      await stopScanner();
    } finally {
      setStarting(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-2xl border border-cyan-400/25 bg-slate-950/80">
        <div
          id={containerId}
          className={`w-full ${active ? "min-h-[260px]" : "hidden"}`}
        />
        {!active && (
          <div className="flex h-[240px] flex-col items-center justify-center gap-3 px-6 text-center">
            <div className="flex h-14 w-14 items-center justify-center rounded-2xl bg-cyan-400/10 ring-1 ring-cyan-400/30">
              <Camera className="h-7 w-7 text-cyan-300" />
            </div>
            <div>
              <p className="font-display text-sm font-semibold text-white">
                Camera QR Scanner Ready
              </p>
              <p className="mt-1 text-xs text-slate-400">
                Point your mobile or webcam camera at the ProofVend machine QR sticker.
              </p>
            </div>
          </div>
        )}
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-xl border border-amber-400/35 bg-amber-500/10 p-3 text-xs text-amber-100">
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-amber-300" />
          <span>{error}</span>
        </div>
      )}

      <div className="flex gap-2.5">
        {!active ? (
          <button
            type="button"
            onClick={startScanner}
            disabled={starting}
            className="btn-primary w-full"
          >
            <Camera className="h-4 w-4" />
            {starting ? "Starting Camera…" : "Start Camera QR Scanner"}
          </button>
        ) : (
          <button
            type="button"
            onClick={stopScanner}
            className="btn-secondary w-full border-rose-400/40 text-rose-200"
          >
            <CameraOff className="h-4 w-4" />
            Stop Camera
          </button>
        )}
      </div>
    </div>
  );
}
