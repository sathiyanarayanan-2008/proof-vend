"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, Camera, CameraOff, Upload } from "lucide-react";

interface QrCameraScannerProps {
  onScanSuccess: (rawText: string) => void;
}

export function QrCameraScanner({ onScanSuccess }: QrCameraScannerProps) {
  const containerId = "pv-qr-reader";
  const scannerRef = useRef<any>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const [active, setActive] = useState(false);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const stopScanner = useCallback(async () => {
    const instance = scannerRef.current;
    scannerRef.current = null;
    try {
      if (instance) {
        const state = instance.getState?.();
        if (state === 2 || state === 3) {
          await instance.stop();
        }
        await instance.clear?.();
      }
    } catch {
      // ignore teardown errors
    } finally {
      setActive(false);
      setStarting(false);
    }
  }, []);

  useEffect(() => {
    return () => {
      stopScanner();
    };
  }, [stopScanner]);

  const startScanner = async () => {
    setError(null);

    if (typeof window !== "undefined") {
      if (!window.isSecureContext) {
        setError(
          "Camera requires HTTPS or http://localhost:3000. Open on localhost or HTTPS, or use Upload QR Image / Manual entry below."
        );
        return;
      }
      if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
        setError(
          "This browser does not expose camera access (navigator.mediaDevices unavailable). Use Upload QR Image or Manual entry below."
        );
        return;
      }
    }

    setStarting(true);

    // Ensure container is visible and laid out before html5-qrcode measures width/height
    await new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve)));

    try {
      const { Html5Qrcode } = await import("html5-qrcode");
      await stopScanner();
      setStarting(true);

      const scanner = new Html5Qrcode(containerId);
      scannerRef.current = scanner;

      const scanConfig = {
        fps: 10,
        qrbox: (viewfinderWidth: number, viewfinderHeight: number) => {
          const edge = Math.max(140, Math.min(240, Math.floor(Math.min(viewfinderWidth, viewfinderHeight) * 0.72)));
          return { width: edge, height: edge };
        },
        aspectRatio: 1.333333,
      };

      const onDecoded = async (decodedText: string) => {
        await stopScanner();
        onScanSuccess(decodedText);
      };

      let cameras: Array<{ id: string; label: string }> = [];
      try {
        cameras = await Html5Qrcode.getCameras();
      } catch {
        // getCameras may require an initial permission prompt; fall back below
      }

      const preferredCamera =
        cameras.find((c) => /back|rear|environment/i.test(c.label)) || cameras[0];

      const targets: Array<string | MediaTrackConstraints> = preferredCamera
        ? [preferredCamera.id]
        : [{ facingMode: "environment" }, { facingMode: "user" }];

      let started = false;
      let lastErr: any = null;
      for (const target of targets) {
        try {
          await scanner.start(target, scanConfig, onDecoded, () => {});
          started = true;
          break;
        } catch (err) {
          lastErr = err;
        }
      }

      if (!started) {
        throw lastErr || new Error("No working camera found on this device.");
      }

      setActive(true);
    } catch (err: any) {
      const msg = String(err?.message || err || "");
      let friendly =
        msg ||
        "Camera access denied or unavailable. Please allow camera permission or use Upload QR Image / Manual Machine ID entry.";
      if (/NotAllowedError|Permission denied|Permission dismissed/i.test(msg)) {
        friendly =
          "Camera permission was blocked in the browser. Click the lock/camera icon in the address bar, allow Camera, and retry — or use Upload QR Image / Manual entry.";
      } else if (/NotFoundError|Requested device not found|no camera/i.test(msg)) {
        friendly =
          "No camera was detected on this device. Use Upload QR Image or Manual Machine ID entry instead.";
      } else if (/NotReadableError|TrackStartError|in use/i.test(msg)) {
        friendly =
          "Your camera is currently in use by another app or tab. Close the other app and try again.";
      }
      setError(friendly);
      await stopScanner();
    } finally {
      setStarting(false);
    }
  };

  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    e.target.value = "";
    if (!file) return;
    setError(null);
    try {
      const { Html5Qrcode } = await import("html5-qrcode");
      await stopScanner();
      const scanner = new Html5Qrcode(containerId);
      const decodedText = await scanner.scanFile(file, false);
      try {
        await scanner.clear();
      } catch {
        // ignore clear error
      }
      onScanSuccess(decodedText);
    } catch {
      setError(
        "Could not read a QR code from that image. Try a clearer image or enter the Machine ID manually."
      );
    }
  };

  const showReader = active || starting;

  return (
    <div className="space-y-3">
      <div className="relative overflow-hidden rounded-2xl border border-cyan-400/25 bg-slate-950/80">
        <div
          id={containerId}
          className={showReader ? "min-h-[260px] w-full [&_video]:w-full [&_video]:rounded-2xl" : "sr-only"}
        />
        {!showReader && (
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

      <input
        ref={fileInputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleFileUpload}
      />

      <div className="flex flex-col gap-2.5 sm:flex-row">
        {!active ? (
          <button
            type="button"
            onClick={startScanner}
            disabled={starting}
            className="btn-primary flex-1"
          >
            <Camera className="h-4 w-4" />
            {starting ? "Starting Camera…" : "Start Camera QR Scanner"}
          </button>
        ) : (
          <button
            type="button"
            onClick={stopScanner}
            className="btn-secondary flex-1 border-rose-400/40 text-rose-200"
          >
            <CameraOff className="h-4 w-4" />
            Stop Camera
          </button>
        )}
        <button
          type="button"
          onClick={() => fileInputRef.current?.click()}
          disabled={starting}
          className="btn-secondary shrink-0"
        >
          <Upload className="h-4 w-4" />
          Upload QR Image
        </button>
      </div>
    </div>
  );
}
