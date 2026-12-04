"""Illustrative historical rates, not live market data."""
from datetime import timedelta
from decimal import Decimal
from sqlalchemy import select
from .models import Currency, ExchangeRate, utc_now

def seed_data(session):
    if session.scalar(select(Currency.id).limit(1)) is not None:
        return
    currencies={code: Currency(code=code, name=name) for code, name in [
        ('USD', 'US Dollar'), ('EUR', 'Euro'), ('TRY', 'Turkish Lira'),
        ('GBP', 'British Pound'), ('JPY', 'Japanese Yen')]}
    session.add_all(currencies.values())
    session.flush()
    now = utc_now().replace(microsecond=0)
    samples={('USD', 'TRY'): ['34.10', '34.25', '34.52'],
               ('USD', 'EUR'): ['0.94', '0.95', '0.95'],
               ('EUR', 'TRY'): ['36.20', '36.31', '36.40']}
    for (base, target), values in samples.items():
        for days, value in zip((2, 1, 0), values):
            session.add(ExchangeRate(base_currency_id=currencies[base].id,
                target_currency_id=currencies[target].id, rate=Decimal(value),
                timestamp=now-timedelta(days=days)))
