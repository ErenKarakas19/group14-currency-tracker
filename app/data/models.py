from datetime import datetime, timezone
from sqlalchemy import String, DateTime, Numeric, ForeignKey, CheckConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from .db import Base

def utc_now():
    return datetime.now(timezone.utc)

class Currency(Base):
    __tablename__='currencies'
    id: Mapped[int]=mapped_column(primary_key=True)
    code: Mapped[str]=mapped_column(String(3), unique=True, nullable=False)
    name: Mapped[str]=mapped_column(String(64), nullable=False)
    created_at = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    __table_args__=(CheckConstraint('length(code) = 3', name='ck_currency_code_length'),)

class ExchangeRate(Base):
    __tablename__='exchange_rates'
    id: Mapped[int]=mapped_column(primary_key=True)
    base_currency_id: Mapped[int]=mapped_column(ForeignKey('currencies.id'), nullable=False)
    target_currency_id: Mapped[int]=mapped_column(ForeignKey('currencies.id'), nullable=False)
    rate=mapped_column(Numeric(18, 6), nullable=False)
    timestamp=mapped_column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    base_currency=relationship(Currency, foreign_keys=[base_currency_id])
    target_currency=relationship(Currency, foreign_keys=[target_currency_id])
    __table_args__=(
        CheckConstraint('rate > 0', name='ck_rate_positive'),
        CheckConstraint('base_currency_id <> target_currency_id', name='ck_rate_distinct'),
        Index('ix_rate_pair_timestamp', 'base_currency_id', 'target_currency_id', 'timestamp'),
    )
