import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import sessionmaker
from sqlalchemy.exc import IntegrityError
from app.data import db, repository as repo
from app.data.models import Currency, ExchangeRate

@pytest.fixture(autouse=True)
def database(monkeypatch):
    engine = create_engine('sqlite:///:memory:')
    monkeypatch.setattr(db, 'engine', engine)
    monkeypatch.setattr(db, 'SessionLocal', sessionmaker(bind=engine))
    db.init_db()
    yield
    engine.dispose()

def test_seed_idempotent():
    db.init_db()
    assert len(repo.list_currencies()) == 5
    with db.SessionLocal() as s:
        assert s.scalar(select(func.count()).select_from(ExchangeRate)) == 9

def test_currency_crud():
    assert repo.get_currency('CAD') is None
    assert repo.create_currency('CAD', 'Canadian Dollar') == {'code': 'CAD', 'name': 'Canadian Dollar'}
    assert repo.get_currency('CAD')['name'] == 'Canadian Dollar'

def test_duplicate():
    with pytest.raises(IntegrityError):
        repo.create_currency('USD', 'Duplicate')
    assert repo.get_currency('USD')['name'] == 'US Dollar'

@pytest.mark.parametrize('base,target,rate', [('USD','TRY',-1), ('USD','TRY',0), ('USD','USD',1)])
def test_constraints(base,target,rate):
    with pytest.raises(IntegrityError):
        repo.add_rate(base,target,rate)

def test_rates():
    new=repo.add_rate('USD','TRY',40.25)
    assert new['timestamp'].endswith('Z')
    assert repo.get_rate('USD','TRY') == new
    assert repo.get_history('USD','TRY')[-1] == new
    latest=repo.get_latest_rates('USD')
    assert [r['target'] for r in latest] == ['EUR','TRY']
    assert latest[-1] == new
    assert repo.get_rate('JPY','GBP') is None

def test_history_bounds():
    from datetime import datetime
    rows=repo.get_history('USD','TRY')
    middle=datetime.fromisoformat(rows[1]['timestamp'].replace('Z','+00:00'))
    assert repo.get_history('USD','TRY',middle,middle) == [rows[1]]

def test_api_real_repository(monkeypatch):
    from app import create_app
    from app.api import dependencies
    monkeypatch.setattr(dependencies, '_repository', repo)
    monkeypatch.setattr(dependencies, '_publisher', lambda rate: None)
    client=create_app({'TESTING': True, 'INIT_DB': False, 'WORKER_ENABLED': False}).test_client()
    response=client.post('/api/rates', json={'base':'USD','target':'TRY','rate':40.5})
    assert response.status_code == 201
    assert client.get('/api/rates/USD/TRY').get_json()['rate'] == 40.5
