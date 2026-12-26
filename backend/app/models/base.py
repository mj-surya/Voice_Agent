import uuid
from datetime import datetime
from decimal import Decimal

from datetime import timezone

from sqlalchemy import JSON, DateTime, ForeignKey, Numeric, String, func
from sqlalchemy.orm import Mapped, declared_attr, mapped_column
from sqlalchemy.types import TypeDecorator

from app.core.db import Base

Money = Numeric(14, 2)        # currency amounts
PreciseMoney = Numeric(16, 6)  # unit costs / provider charges
Quantity = Numeric(16, 4)


class UTCDateTime(TypeDecorator):
    """Timezone-aware UTC datetimes on every backend. SQLite drops tzinfo, so attach UTC on load; normalise on save."""
    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc) if value is not None else None

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value


def new_id() -> str:
    return uuid.uuid4().hex


class IdMixin:
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        UTCDateTime(), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TenantScoped:
    """Rows owned by exactly one workspace. Queries are automatically filtered — see app.core.tenancy."""

    @declared_attr
    def workspace_id(cls) -> Mapped[str]:
        return mapped_column(String(32), ForeignKey("workspaces.id", ondelete="CASCADE"), index=True, nullable=False)


__all__ = ["UTCDateTime", "Base", "IdMixin", "TimestampMixin", "TenantScoped", "Money", "PreciseMoney", "Quantity", "JSON",
           "Decimal", "new_id"]
