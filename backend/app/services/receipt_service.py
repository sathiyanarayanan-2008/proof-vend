"""Digital Service Receipt generation, SHA-256 integrity hash & PDF export (Phase 7).

Verification status classification rules (strict, honest):
- SIMULATED  : Transaction used simulation telemetry (NEVER physically VERIFIED!)
- FAILED     : Delivered 0 L or transaction status in {FAILED, CANCELLED, FAULT_STOPPED} with 0 L
- PARTIAL    : Delivered > 0 L but less than requested_litres (or incomplete sensor check)
- VERIFIED   : Non-simulated physical hardware telemetry passed backend validation AND full delivery completed
- UNVERIFIED : Non-simulated transaction lacking verified physical sensor evidence
"""

from datetime import datetime, timezone
from decimal import Decimal
import hashlib
from io import BytesIO
import uuid

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from ..models_v2 import FaultEvent, Receipt, V2Device, V2Transaction


def classify_receipt_status(tx: V2Transaction) -> str:
    if tx.is_simulated:
        if tx.delivered_litres == Decimal("0.000") or tx.status in {"FAILED", "CANCELLED"}:
            return "FAILED"
        return "SIMULATED"
    if tx.status in {"FAILED", "CANCELLED"} or tx.delivered_litres == Decimal("0.000"):
        return "FAILED"
    if not tx.sensor_verified:
        return "UNVERIFIED"
    if tx.delivered_litres < tx.requested_litres or tx.status == "FAULT_STOPPED":
        return "PARTIAL"
    return "VERIFIED"


def compute_integrity_hash(
    receipt_number: str,
    transaction_id: str,
    machine_code: str,
    delivered_litres: Decimal,
    amount_paid: Decimal,
    actual_charge: Decimal,
    refund_amount: Decimal,
    verification_status: str,
    sensor_source: str,
) -> str:
    canonical = "|".join(
        [
            receipt_number,
            str(transaction_id),
            machine_code,
            f"{Decimal(delivered_litres):.3f}",
            f"{Decimal(amount_paid):.2f}",
            f"{Decimal(actual_charge):.2f}",
            f"{Decimal(refund_amount):.2f}",
            verification_status,
            sensor_source,
        ]
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def ensure_receipt(db: Session, tx: V2Transaction, customer_email: str | None = None) -> Receipt:
    existing = db.query(Receipt).filter(Receipt.transaction_id == tx.id).first()
    if existing:
        if not existing.integrity_hash:
            existing.verification_status = classify_receipt_status(tx)
            existing.integrity_hash = compute_integrity_hash(
                existing.receipt_number,
                str(tx.id),
                existing.machine_code,
                existing.delivered_litres,
                existing.amount_paid,
                existing.actual_charge,
                existing.refund_amount,
                existing.verification_status,
                existing.sensor_source,
            )
            db.flush()
        return existing

    faults = db.query(FaultEvent).filter(FaultEvent.transaction_id == tx.id).all()
    fault_summary = (
        "; ".join(f"{f.fault_code} ({f.severity}): {f.message}" for f in faults)
        if faults
        else None
    )
    refund_status = tx.refund.status if tx.refund else ("NOT_ELIGIBLE" if tx.refund_due == Decimal("0.00") else "ELIGIBLE")
    v_status = classify_receipt_status(tx)
    source = (
        "ESP32_HARDWARE"
        if (tx.sensor_verified and not tx.is_simulated)
        else ("SIMULATED_TELEMETRY" if tx.is_simulated else "UNVERIFIED")
    )
    machine_code = tx.machine.machine_code if tx.machine else "UNKNOWN"
    dev_uid = None
    if tx.device_id:
        dev = db.get(V2Device, tx.device_id)
        dev_uid = dev.device_uid if dev else None

    rcp_num = f"PV-RCP-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    i_hash = compute_integrity_hash(
        rcp_num,
        str(tx.id),
        machine_code,
        tx.delivered_litres,
        tx.amount_paid,
        tx.actual_charge,
        tx.refund_due,
        v_status,
        source,
    )

    receipt = Receipt(
        receipt_number=rcp_num,
        transaction_id=tx.id,
        machine_code=machine_code,
        device_uid=dev_uid,
        customer_email=customer_email,
        requested_litres=tx.requested_litres,
        delivered_litres=tx.delivered_litres,
        price_per_litre=tx.price_per_litre,
        amount_paid=tx.amount_paid,
        actual_charge=tx.actual_charge,
        refund_amount=tx.refund_due,
        verification_status=v_status,
        sensor_verified=bool(tx.sensor_verified and not tx.is_simulated),
        sensor_source=source,
        integrity_hash=i_hash,
        delivery_started_at=tx.started_at,
        delivery_completed_at=tx.completed_at,
        fault_summary=fault_summary,
        refund_status=refund_status,
    )
    db.add(receipt)
    db.flush()
    return receipt


def build_receipt_pdf(receipt: Receipt, tx: V2Transaction) -> bytes:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=20 * mm,
        rightMargin=20 * mm,
        topMargin=20 * mm,
        bottomMargin=20 * mm,
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("<b>PROOFVEND 2.0 — DIGITAL SERVICE RECEIPT</b>", styles["Title"]))
    elements.append(Paragraph("<i>Pay Only For What You Actually Receive.</i>", styles["Normal"]))
    elements.append(Spacer(1, 10))

    mode_label = "SIMULATION MODE (Not Physical Proof)" if tx.is_simulated else "HARDWARE MODE (ESP32)"
    rows = [
        ["Receipt Number", receipt.receipt_number],
        ["Verification Status", receipt.verification_status],
        ["Integrity Hash (SHA-256)", (receipt.integrity_hash or "—")[:32] + "…"],
        ["Transaction ID", str(tx.id)],
        ["Reference Code", tx.reference_code],
        ["Machine / Device", f"{receipt.machine_code} / {receipt.device_uid or 'Unlinked'}"],
        ["Payment ID", str(tx.payment.id) if tx.payment else "Unpaid"],
        ["Operating Mode", mode_label],
        ["Delivery Start (UTC)", receipt.delivery_started_at.isoformat() if receipt.delivery_started_at else "—"],
        ["Delivery End (UTC)", receipt.delivery_completed_at.isoformat() if receipt.delivery_completed_at else "—"],
        ["Requested Quantity", f"{receipt.requested_litres} L"],
        ["Verified Delivered Qty", f"{receipt.delivered_litres} L"],
        ["Price Per Litre", f"INR {receipt.price_per_litre}"],
        ["Original Payment", f"INR {receipt.amount_paid}"],
        ["Final Charge", f"INR {receipt.actual_charge}"],
        ["Refund Amount", f"INR {receipt.refund_amount}"],
        ["Refund Processed", f"INR {tx.refund_processed}"],
        ["Refund Status", receipt.refund_status],
        ["Physical Sensor Verified", "YES" if (receipt.sensor_verified and not tx.is_simulated) else "NO"],
        ["Sensor Source", receipt.sensor_source],
        ["Fault Information", receipt.fault_summary or "None reported"],
        ["Issued At (UTC)", receipt.issued_at.isoformat()],
    ]

    table = Table(rows, colWidths=[65 * mm, 105 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (0, -1), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (0, -1), colors.HexColor("#67e8f9")),
                ("BACKGROUND", (1, 0), (1, -1), colors.HexColor("#f8fafc")),
                ("TEXTCOLOR", (1, 0), (1, -1), colors.HexColor("#0f172a")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 8),
                ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    elements.append(table)
    elements.append(Spacer(1, 14))
    elements.append(
        Paragraph(
            "Verification Notice: Scan or visit /verify/"
            + receipt.receipt_number
            + " to verify receipt integrity without exposing private customer details. "
            "Simulated telemetry receipts are never treated as physical delivery proof.",
            styles["Italic"],
        )
    )
    doc.build(elements)
    return buffer.getvalue()
