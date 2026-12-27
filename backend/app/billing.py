"""Strict Decimal billing engine for ProofVend."""

from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MONEY_Q = Decimal("0.01")
LITRE_Q = Decimal("0.001")
ZERO_MONEY = Decimal("0.00")
ZERO_LITRE = Decimal("0.000")


class BillingError(ValueError):
    """Raised when billing invariants are violated."""


def to_decimal(value: Decimal | int | float | str) -> Decimal:
    if isinstance(value, Decimal):
        return value
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise BillingError(f"Invalid decimal value: {value!r}") from exc


def round_money(value: Decimal | int | float | str) -> Decimal:
    return to_decimal(value).quantize(MONEY_Q, rounding=ROUND_HALF_UP)


def round_litres(value: Decimal | int | float | str) -> Decimal:
    return to_decimal(value).quantize(LITRE_Q, rounding=ROUND_HALF_UP)


def calculate_estimated_amount(requested_litres: Decimal, price_per_litre: Decimal) -> Decimal:
    litres = round_litres(requested_litres)
    price = round_money(price_per_litre)
    if litres <= ZERO_LITRE:
        raise BillingError("Requested litres must be greater than zero.")
    if price <= ZERO_MONEY:
        raise BillingError("Price per litre must be greater than zero.")
    return round_money(litres * price)


@dataclass(frozen=True)
class BillingResult:
    delivered_litres: Decimal
    price_per_litre: Decimal
    amount_paid: Decimal
    raw_charge: Decimal
    actual_charge: Decimal
    refund_due: Decimal
    over_delivery_capped: bool


def calculate_final_billing(
    delivered_litres: Decimal,
    price_per_litre: Decimal,
    amount_paid: Decimal,
) -> BillingResult:
    litres = round_litres(delivered_litres)
    price = round_money(price_per_litre)
    paid = round_money(amount_paid)

    if litres < ZERO_LITRE:
        raise BillingError("Delivered quantity cannot be negative.")
    if price < ZERO_MONEY:
        raise BillingError("Price per litre cannot be negative.")
    if paid < ZERO_MONEY:
        raise BillingError("Amount paid cannot be negative.")

    raw_charge = round_money(litres * price)
    over_delivery_capped = raw_charge > paid
    actual_charge = paid if over_delivery_capped else raw_charge
    refund_due = round_money(paid - actual_charge)

    if actual_charge > paid:
        raise BillingError("Actual charge cannot exceed amount paid.")
    if refund_due < ZERO_MONEY:
        raise BillingError("Refund due cannot be negative.")

    return BillingResult(
        delivered_litres=litres,
        price_per_litre=price,
        amount_paid=paid,
        raw_charge=raw_charge,
        actual_charge=actual_charge,
        refund_due=refund_due,
        over_delivery_capped=over_delivery_capped,
    )
