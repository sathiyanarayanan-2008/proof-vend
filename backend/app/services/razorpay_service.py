"""Razorpay Test Mode Payment & Refund Engine.

Security guarantees:
- Order creation happens strictly on the server (using Decimal -> paise integer).
- Payment confirmation requires server-side HMAC-SHA256 signature verification
  (`order_id|payment_id` signed with RAZORPAY_KEY_SECRET).
- Webhook confirmation verifies `X-Razorpay-Signature` with RAZORPAY_WEBHOOK_SECRET.
- When Razorpay keys are NOT configured in `.env`, this service explicitly runs in
  DEMO_TEST_FALLBACK mode and NEVER fabricates real Razorpay API confirmations.
"""

from dataclasses import dataclass
from decimal import Decimal
import hashlib
import hmac
import uuid

import httpx

from ..billing import round_money
from ..config import get_settings


RAZORPAY_API_BASE = "https://api.razorpay.com/v1"


@dataclass(frozen=True)
class RazorpayOrderResult:
    provider: str
    order_id: str
    amount: Decimal
    amount_paise: int
    currency: str
    is_demo: bool
    key_id_public: str | None
    note: str


@dataclass(frozen=True)
class RazorpayRefundResult:
    refund_id: str
    status: str
    amount: Decimal
    is_demo: bool
    note: str


def to_paise(amount_inr: Decimal) -> int:
    return int((round_money(amount_inr) * Decimal("100")).to_integral_value())


def create_razorpay_order(amount_inr: Decimal, receipt: str, notes: dict | None = None) -> RazorpayOrderResult:
    settings = get_settings()
    amt = round_money(amount_inr)
    paise = to_paise(amt)

    if settings.razorpay_configured:
        payload = {
            "amount": paise,
            "currency": "INR",
            "receipt": receipt[:40],
            "notes": notes or {"project": "ProofVend 2.0"},
        }
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                f"{RAZORPAY_API_BASE}/orders",
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                json=payload,
            )
            resp.raise_for_status()
            data = resp.json()
        return RazorpayOrderResult(
            provider="RAZORPAY_TEST",
            order_id=data["id"],
            amount=amt,
            amount_paise=paise,
            currency="INR",
            is_demo=False,
            key_id_public=settings.razorpay_key_id,
            note="Razorpay Test Mode order created via server API.",
        )

    # Explicit honest fallback when keys are absent
    demo_order_id = f"order_demo_{uuid.uuid4().hex[:14]}"
    return RazorpayOrderResult(
        provider="DEMO_TEST_FALLBACK",
        order_id=demo_order_id,
        amount=amt,
        amount_paise=paise,
        currency="INR",
        is_demo=True,
        key_id_public=None,
        note=(
            "DEMO_TEST_FALLBACK: RAZORPAY_KEY_ID / RAZORPAY_KEY_SECRET not set. "
            "No live Razorpay order was created and no real money will move."
        ),
    )


def verify_payment_signature(order_id: str, payment_id: str, signature: str) -> bool:
    settings = get_settings()
    if not settings.razorpay_configured:
        return False
    message = f"{order_id}|{payment_id}".encode("utf-8")
    expected = hmac.new(
        settings.razorpay_key_secret.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature.strip())


def verify_webhook_signature(raw_body: bytes, signature_header: str | None) -> bool:
    settings = get_settings()
    if not settings.razorpay_webhook_secret or not signature_header:
        return False
    expected = hmac.new(
        settings.razorpay_webhook_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def issue_razorpay_refund(
    payment_id: str,
    amount_inr: Decimal,
    idempotency_key: str,
    reason: str,
) -> RazorpayRefundResult:
    settings = get_settings()
    amt = round_money(amount_inr)
    paise = to_paise(amt)

    if settings.razorpay_configured and payment_id and not payment_id.startswith("pay_demo_"):
        with httpx.Client(timeout=10.0) as client:
            resp = client.post(
                f"{RAZORPAY_API_BASE}/payments/{payment_id}/refund",
                auth=(settings.razorpay_key_id, settings.razorpay_key_secret),
                headers={"X-Payout-Idempotency": idempotency_key},
                json={"amount": paise, "notes": {"reason": reason[:200]}},
            )
            resp.raise_for_status()
            data = resp.json()
        return RazorpayRefundResult(
            refund_id=data["id"],
            status="PROCESSED",
            amount=amt,
            is_demo=False,
            note="Refund issued via Razorpay Test Mode API.",
        )

    return RazorpayRefundResult(
        refund_id=f"rfnd_demo_{uuid.uuid4().hex[:14]}",
        status="DEMO_PROCESSED",
        amount=amt,
        is_demo=True,
        note="DEMO_PROCESSED: Virtual refund logged locally. Configure Razorpay Test Mode keys for real test refunds.",
    )
