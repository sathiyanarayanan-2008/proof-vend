"""Legacy v1 payment provider kept intact alongside Razorpay Test Mode service."""

from dataclasses import dataclass
from decimal import Decimal
import uuid

from .billing import round_money


@dataclass(frozen=True)
class PaymentResult:
    success: bool
    provider: str
    reference_id: str
    status: str
    amount: Decimal
    is_demo: bool
    note: str


class DemoPaymentProvider:
    PROVIDER_NAME = "DEMO_PAYMENT_GATEWAY"

    def capture(self, amount: Decimal, method: str, _tx_id: str) -> PaymentResult:
        amt = round_money(amount)
        return PaymentResult(
            success=True,
            provider=self.PROVIDER_NAME,
            reference_id=f"DEMO-PAY-{uuid.uuid4().hex[:10].upper()}",
            status="DEMO_CAPTURED",
            amount=amt,
            is_demo=True,
            note=f"DEMO PAYMENT MODE ({method}): ₹{amt} authorized virtually. No real money transferred.",
        )


def get_payment_provider() -> DemoPaymentProvider:
    return DemoPaymentProvider()
