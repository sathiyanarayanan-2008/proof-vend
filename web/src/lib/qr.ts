/**
 * Safe QR payload extraction & format validation for ProofVend 2.0.
 * NOTE: Client-side parsing only normalizes the token; final authority
 * ALWAYS comes from backend `GET /api/v2/qr/verify/{token}`.
 */

export interface ParsedQrResult {
  valid: boolean;
  token?: string;
  error?: string;
}

const TOKEN_PATTERN = /^[A-Za-z0-9_-]{3,80}$/;

export function parseProofVendQrPayload(raw: string): ParsedQrResult {
  const trimmed = (raw || "").trim();
  if (!trimmed) {
    return { valid: false, error: "QR payload is empty." };
  }

  // 1. JSON payload: {"qr_token": "..."} or {"machine_code": "..."}
  if (trimmed.startsWith("{")) {
    try {
      const obj = JSON.parse(trimmed) as Record<string, unknown>;
      const candidate = String(obj.qr_token || obj.machine_code || obj.machineId || "").trim();
      if (TOKEN_PATTERN.test(candidate)) {
        return { valid: true, token: candidate };
      }
      return { valid: false, error: "QR JSON does not contain a valid machine token." };
    } catch {
      return { valid: false, error: "Malformed JSON inside QR code." };
    }
  }

  // 2. Full URL payload: https://.../machines/PV-M01?qr=QR-PV-M01-SIM
  if (trimmed.startsWith("http://") || trimmed.startsWith("https://")) {
    try {
      const url = new URL(trimmed);
      const qrParam = url.searchParams.get("qr") || url.searchParams.get("token");
      if (qrParam && TOKEN_PATTERN.test(qrParam.trim())) {
        return { valid: true, token: qrParam.trim() };
      }
      const match = url.pathname.match(/\/machines\/([A-Za-z0-9_-]{3,40})/i);
      if (match && match[1]) {
        return { valid: true, token: match[1].toUpperCase() };
      }
      return { valid: false, error: "URL QR code does not reference a ProofVend machine." };
    } catch {
      return { valid: false, error: "Invalid URL format in QR code." };
    }
  }

  // 3. Raw token or machine code
  if (TOKEN_PATTERN.test(trimmed)) {
    return { valid: true, token: trimmed };
  }

  return {
    valid: false,
    error: "Invalid QR format. Only letters, numbers, dashes, and underscores are allowed.",
  };
}
