from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import UTCDateTime, Base, IdMixin, Money, TenantScoped, TimestampMixin


class SubscriptionPlan(IdMixin, TimestampMixin, Base):
    __tablename__ = "subscription_plans"
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str | None] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    monthly_price: Mapped[Decimal] = mapped_column(Money, default=0)
    yearly_price: Mapped[Decimal] = mapped_column(Money, default=0)
    included_minutes: Mapped[int] = mapped_column(Integer, default=0)
    included_ai_minutes: Mapped[int] = mapped_column(Integer, default=0)
    max_agents: Mapped[int] = mapped_column(Integer, default=1)
    max_numbers: Mapped[int] = mapped_column(Integer, default=1)
    max_users: Mapped[int] = mapped_column(Integer, default=1)
    max_concurrent_calls: Mapped[int] = mapped_column(Integer, default=1)
    overage_per_minute: Mapped[Decimal] = mapped_column(Money, default=0)
    extra_agent_price: Mapped[Decimal] = mapped_column(Money, default=0)
    trial_days: Mapped[int] = mapped_column(Integer, default=14)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    is_public: Mapped[bool] = mapped_column(Boolean, default=True)
    is_enterprise: Mapped[bool] = mapped_column(Boolean, default=False)
    features: Mapped[list] = mapped_column(JSON, default=list)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    version: Mapped[int] = mapped_column(Integer, default=1)
    gateway_monthly_plan_ref: Mapped[str | None] = mapped_column(String(80))
    gateway_yearly_plan_ref: Mapped[str | None] = mapped_column(String(80))
    gateway_plan_version: Mapped[int] = mapped_column(Integer, default=0)
    gateway_monthly_plan_version: Mapped[int] = mapped_column(Integer, default=0)
    gateway_yearly_plan_version: Mapped[int] = mapped_column(Integer, default=0)
    gateway_monthly_tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    gateway_yearly_tax_rate: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)


class SubscriptionPlanVersion(IdMixin, TimestampMixin, Base):
    """Immutable snapshot of a plan's pricing each time it changes."""
    __tablename__ = "subscription_plan_versions"
    __table_args__ = (UniqueConstraint("plan_id", "version"),)
    plan_id: Mapped[str] = mapped_column(ForeignKey("subscription_plans.id", ondelete="CASCADE"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    changed_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class Subscription(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "subscriptions"
    plan_id: Mapped[str] = mapped_column(ForeignKey("subscription_plans.id"))
    plan_version: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="trialing")  # trialing|active|past_due|cancelled|expired
    billing_cycle: Mapped[str] = mapped_column(String(10), default="monthly")  # monthly|yearly
    current_period_start: Mapped[datetime | None] = mapped_column(UTCDateTime())
    current_period_end: Mapped[datetime | None] = mapped_column(UTCDateTime())
    trial_ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    cancel_at_period_end: Mapped[bool] = mapped_column(Boolean, default=False)
    cancelled_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    gateway_ref: Mapped[str | None] = mapped_column(String(80), index=True)
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), default=0)
    extra_agents: Mapped[int] = mapped_column(Integer, default=0)
    past_due_since: Mapped[datetime | None] = mapped_column(UTCDateTime())
    dunning_attempts: Mapped[int] = mapped_column(Integer, default=0)
    last_dunning_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    last_usage_invoice_period_end: Mapped[date | None] = mapped_column(Date)
    plan: Mapped[SubscriptionPlan] = relationship(lazy="joined")


class Invoice(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "invoices"
    number: Mapped[str] = mapped_column(String(40), unique=True)
    subscription_id: Mapped[str | None] = mapped_column(ForeignKey("subscriptions.id"))
    status: Mapped[str] = mapped_column(String(20), default="draft")  # draft|issued|paid|void
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    subtotal: Mapped[Decimal] = mapped_column(Money, default=0)
    tax_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    total: Mapped[Decimal] = mapped_column(Money, default=0)
    line_items: Mapped[list] = mapped_column(JSON, default=list)
    period_start: Mapped[date | None] = mapped_column(Date)
    period_end: Mapped[date | None] = mapped_column(Date)
    issued_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    due_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Payment(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "payments"
    subscription_id: Mapped[str | None] = mapped_column(ForeignKey("subscriptions.id"))
    invoice_id: Mapped[str | None] = mapped_column(ForeignKey("invoices.id"))
    amount: Mapped[Decimal] = mapped_column(Money)
    tax_amount: Mapped[Decimal] = mapped_column(Money, default=0)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(20), default="created")  # created|authorized|captured|failed|refunded
    gateway_payment_ref: Mapped[str | None] = mapped_column(String(80), unique=True)
    gateway_order_ref: Mapped[str | None] = mapped_column(String(80), index=True)
    method: Mapped[str | None] = mapped_column(String(40))
    failure_reason: Mapped[str | None] = mapped_column(String(300))
    paid_at: Mapped[datetime | None] = mapped_column(UTCDateTime())


class Refund(IdMixin, TimestampMixin, TenantScoped, Base):
    __tablename__ = "refunds"
    payment_id: Mapped[str] = mapped_column(ForeignKey("payments.id"), index=True)
    amount: Mapped[Decimal] = mapped_column(Money)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    reason: Mapped[str | None] = mapped_column(String(300))
    gateway_refund_ref: Mapped[str | None] = mapped_column(String(80), unique=True)
