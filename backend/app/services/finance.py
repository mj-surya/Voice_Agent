"""Provider actuals and invoice reconciliation helpers."""
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import utcnow
from app.models import CostRecord, Conversation, ProviderInvoice


def record_conversation_cost(db: Session, conversation: Conversation) -> CostRecord | None:
    amount = conversation.provider_cost_amount
    if amount is None or not conversation.external_ref:
        return None
    source_ref = f"voice_ai:{conversation.external_ref}"
    existing = db.scalar(select(CostRecord).where(CostRecord.source_ref == source_ref))
    if existing:
        existing.amount = amount
        existing.currency = conversation.provider_cost_currency or "INR"
        existing.incurred_on = (conversation.started_at or utcnow()).date()
        return existing
    row = CostRecord(workspace_id=conversation.workspace_id, category="voice_ai_conversation", basis="provider_api",
                     amount=amount, currency=conversation.provider_cost_currency or "INR",
                     units=Decimal(conversation.duration_seconds or 0), unit_type="seconds",
                     incurred_on=(conversation.started_at or utcnow()).date(), source_ref=source_ref,
                     is_demo=conversation.is_demo)
    db.add(row)
    return row


def record_telephony_cost(db: Session, *, workspace_id: str, call_record_id: str, call_ref: str,
                          amount: Decimal, currency: str, incurred_on: date, is_demo: bool) -> CostRecord:
    source_ref = f"telephony:{call_ref}"
    row = db.scalar(select(CostRecord).where(CostRecord.source_ref == source_ref))
    if not row:
        row = CostRecord(workspace_id=workspace_id, category="telephony_call", basis="provider_api",
                         amount=amount, currency=currency, incurred_on=incurred_on, call_record_id=call_record_id,
                         source_ref=source_ref, is_demo=is_demo)
        db.add(row)
    else:
        row.amount, row.currency, row.incurred_on = amount, currency, incurred_on
        row.call_record_id, row.workspace_id, row.is_demo = call_record_id, workspace_id, is_demo
    return row


def add_provider_invoice(db: Session, *, service: str, invoice_number: str, period_start: date, period_end: date,
                         amount: Decimal, tax_amount: Decimal, currency: str, file_ref: str | None,
                         uploaded_by_id: str | None) -> ProviderInvoice:
    row = ProviderInvoice(service=service, invoice_number=invoice_number, period_start=period_start,
                          period_end=period_end, amount=amount, tax_amount=tax_amount, currency=currency,
                          file_ref=file_ref, uploaded_by_id=uploaded_by_id)
    db.add(row)
    db.flush()
    mapping = {"telephony": "telephony_call", "voice_ai": "voice_ai_conversation", "payments": "payment_fees"}
    category = mapping.get(service, service)
    estimates = db.scalars(select(CostRecord).where(CostRecord.category == category, CostRecord.basis == "estimate",
        CostRecord.incurred_on >= period_start, CostRecord.incurred_on <= period_end,
        CostRecord.reconciled_at.is_(None))).all()
    now: datetime = utcnow()
    for estimate in estimates:
        estimate.reconciled_at = now
        estimate.notes = ((estimate.notes + "\n") if estimate.notes else "") + f"Reconciled against invoice {invoice_number}."
    db.add(CostRecord(workspace_id=None, category=category, basis="invoice", amount=amount,
                      tax_amount=tax_amount, currency=currency, incurred_on=period_end,
                      provider_invoice_id=row.id, source_ref=f"invoice:{service}:{invoice_number}",
                      notes=f"Provider invoice {invoice_number}", is_demo=False))
    row.reconciled_at = now
    return row
