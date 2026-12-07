"""Public data contract used by the REST API."""
from datetime import timezone
from decimal import Decimal
from sqlalchemy import select, func
from sqlalchemy.orm import aliased
from . import db
from .models import Currency, ExchangeRate

def _currency(c):
    return {'code': c.code, 'name': c.name}

def _rate(row, base, target):
    ts=row.timestamp
    if ts.tzinfo is None:
        ts=ts.replace(tzinfo=timezone.utc)
    return {'base': base, 'target': target, 'rate': float(row.rate),
            'timestamp': ts.astimezone(timezone.utc).isoformat().replace('+00:00', 'Z')}

def list_currencies():
    with db.SessionLocal() as s:
        return [_currency(c) for c in s.scalars(select(Currency).order_by(Currency.code))]

def get_currency(code):
    with db.SessionLocal() as s:
        c=s.scalar(select(Currency).where(Currency.code == code))
        return _currency(c) if c else None

def create_currency(code, name):
    with db.SessionLocal.begin() as s:
        c=Currency(code=code, name=name)
        s.add(c)
        s.flush()
        return _currency(c)

def _query(base, target=None):
    b, t=aliased(Currency), aliased(Currency)
    q=(select(ExchangeRate, b.code, t.code)
         .join(b, ExchangeRate.base_currency_id == b.id)
         .join(t, ExchangeRate.target_currency_id == t.id).where(b.code == base))
    if target is not None:
        q=q.where(t.code == target)
    return q, t

def get_latest_rates(base):
    # Rank each pair by timestamp, then ID to resolve equal timestamps deterministically.
    ranked=select(ExchangeRate.id, func.row_number().over(
        partition_by=(ExchangeRate.base_currency_id, ExchangeRate.target_currency_id),
        order_by=(ExchangeRate.timestamp.desc(), ExchangeRate.id.desc())).label('rn')).subquery()
    q, t=_query(base)
    q=q.join(ranked, ranked.c.id == ExchangeRate.id).where(ranked.c.rn == 1).order_by(t.code)
    with db.SessionLocal() as s:
        return [_rate(*r) for r in s.execute(q)]

def get_rate(base, target):
    q, _=_query(base, target)
    with db.SessionLocal() as s:
        row=s.execute(q.order_by(ExchangeRate.timestamp.desc(), ExchangeRate.id.desc()).limit(1)).first()
        return _rate(*row) if row else None

def get_history(base, target, start=None, end=None):
    q, _=_query(base, target)
    if start is not None:
        q=q.where(ExchangeRate.timestamp >= start)
    if end is not None:
        q=q.where(ExchangeRate.timestamp <= end)
    with db.SessionLocal() as s:
        return [_rate(*r) for r in s.execute(q.order_by(ExchangeRate.timestamp, ExchangeRate.id))]

def add_rate(base, target, rate):
    with db.SessionLocal.begin() as s:
        ids=dict(s.execute(select(Currency.code, Currency.id).where(Currency.code.in_([base, target]))).all())
        if base not in ids or target not in ids:
            raise ValueError('Unknown currency')
        row=ExchangeRate(base_currency_id=ids[base], target_currency_id=ids[target], rate=Decimal(str(rate)))
        s.add(row)
        s.flush()
        s.refresh(row)
        return _rate(row, base, target)
