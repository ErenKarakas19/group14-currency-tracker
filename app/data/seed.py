
"""Seed the supported currencies without sample exchange rates."""
from sqlalchemy import select
from .models import Currency

def seed_data(session):
    if session.scalar(select(Currency.id).limit(1)) is not None:
        return

    currencies = [
        Currency(code='USD', name='US Dollar'),
        Currency(code='EUR', name='Euro'),
        Currency(code='TRY', name='Turkish Lira'),
        Currency(code='GBP', name='British Pound'),
        Currency(code='JPY', name='Japanese Yen'),
    ]

    session.add_all(currencies)
    session.flush()
