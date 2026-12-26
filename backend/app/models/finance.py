from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import UTCDateTime, Base, IdMixin, Money, PreciseMoney, Quantity, TenantScoped, TimestampMixin

# Cost basis makes the actual-vs-estimate distinction explicit everywhere.
COST_BASIS = ("invoice", "provider_api", "estimate")


class UsageRecord(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "usage_records"
    metric: Mapped[str] = mapped_column(String(30), index=True)  # telephony_minutes|ai_minutes|ai_credits|tts_characters
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    unit: Mapped[str] = mapped_column(String(20))
    usage_date: Mapped[date] = mapped_column(Date, index=True)
    source: Mapped[str] = mapped_column(String(20), default="platform")  # platform|provider_api
    reference: Mapped[str | None] = mapped_column(String(80))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class CostRecord(IdMixin, TimestampMixin, Base):
    """Operational cost. workspace_id NULL = unattributed platform-level cost (e.g. account fees)."""
    __tablename__ = "cost_records"
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="SET NULL"), index=True)
    category: Mapped[str] = mapped_column(String(30), index=True)
    basis: Mapped[str] = mapped_column(String(16))  # invoice|provider_api|estimate
    amount: Mapped[Decimal] = mapped_column(PreciseMoney)
    tax_amount: Mapped[Decimal] = mapped_column(PreciseMoney, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    units: Mapped[Decimal | None] = mapped_column(Quantity)
    unit_type: Mapped[str | None] = mapped_column(String(20))  # minutes|credits|characters|months
    incurred_on: Mapped[date] = mapped_column(Date, index=True)
    call_record_id: Mapped[str | None] = mapped_column(ForeignKey("call_records.id", ondelete="SET NULL"))
    provider_invoice_id: Mapped[str | None] = mapped_column(ForeignKey("provider_invoices.id", ondelete="SET NULL"))
    source_ref: Mapped[str | None] = mapped_column(String(120))
    notes: Mapped[str | None] = mapped_column(Text)
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)
    reconciled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class ProviderInvoice(IdMixin, TimestampMixin, Base):
    """Uploaded upstream invoices for reconciliation. service is generic: telephony|voice_ai|payments|other."""
    __tablename__ = "provider_invoices"
    __table_args__ = (UniqueConstraint("service", "invoice_number"),)
    service: Mapped[str] = mapped_column(String(20))
    invoice_number: Mapped[str] = mapped_column(String(80))
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    amount: Mapped[Decimal] = mapped_column(PreciseMoney)
    tax_amount: Mapped[Decimal] = mapped_column(PreciseMoney, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    file_ref: Mapped[str | None] = mapped_column(String(500))
    reconciled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    uploaded_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class RevenueRecord(IdMixin, TimestampMixin, TenantScoped, Base):
    """Recognised revenue, net of tax. Negative amounts for refunds/discounts/credits."""
    __tablename__ = "revenue_records"
    category: Mapped[str] = mapped_column(String(20), index=True)  # subscription|extra_agent|overage|addon|refund|discount|credit
    amount: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    recognized_on: Mapped[date] = mapped_column(Date, index=True)
    payment_id: Mapped[str | None] = mapped_column(ForeignKey("payments.id", ondelete="SET NULL"))
    invoice_id: Mapped[str | None] = mapped_column(ForeignKey("invoices.id", ondelete="SET NULL"))
    description: Mapped[str | None] = mapped_column(String(300))
    is_demo: Mapped[bool] = mapped_column(Boolean, default=False)


class FinancialTransaction(IdMixin, TimestampMixin, Base):
    """Double-entry style ledger line for reconciliation and exports."""
    __tablename__ = "financial_transactions"
    workspace_id: Mapped[str | None] = mapped_column(ForeignKey("workspaces.id", ondelete="SET NULL"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    direction: Mapped[str] = mapped_column(String(6))  # credit|debit
    amount: Mapped[Decimal] = mapped_column(PreciseMoney)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    reference_type: Mapped[str | None] = mapped_column(String(40))
    reference_id: Mapped[str | None] = mapped_column(String(32))
    occurred_at: Mapped[datetime] = mapped_column(UTCDateTime(), index=True)
