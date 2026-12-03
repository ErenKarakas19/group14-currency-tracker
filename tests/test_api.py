"""API layer tests. They run independently of the Data/Messaging layers (using mocks).

Run:  pytest -v tests/test_api.py
"""
from datetime import datetime, timedelta, timezone

import pytest

from app import create_app
from app.api import dependencies
from app.api.mocks import MockRepository


@pytest.fixture
def published():
    """List that captures published messages."""
    return []


@pytest.fixture
def client(published):
    dependencies.set_repository(MockRepository())
    dependencies.set_publisher(published.append)
    app = create_app({"TESTING": True, "INIT_DB": False})
    yield app.test_client()
    dependencies.set_repository(None)
    dependencies.set_publisher(None)


def assert_error(resp, status, code):
    assert resp.status_code == status, resp.get_json()
    body = resp.get_json()
    assert body["error"]["code"] == code
    assert body["error"]["message"]


# ---------- Currencies ----------

def test_list_currencies(client):
    resp = client.get("/api/currencies")
    assert resp.status_code == 200
    codes = [c["code"] for c in resp.get_json()]
    assert codes == ["EUR", "GBP", "JPY", "TRY", "USD"]


def test_create_currency(client):
    resp = client.post("/api/currencies", json={"code": "chf", "name": " Swiss Franc "})
    assert resp.status_code == 201
    assert resp.get_json() == {"code": "CHF", "name": "Swiss Franc"}
    assert resp.headers["Location"].endswith("/api/currencies/CHF")
    assert client.get("/api/currencies/CHF").status_code == 200


def test_create_currency_duplicate_returns_409(client):
    assert_error(client.post("/api/currencies", json={"code": "USD", "name": "Dollar"}), 409, "CONFLICT")


@pytest.mark.parametrize("payload", [
    {"code": "US", "name": "x"},
    {"code": "US1", "name": "x"},
    {"code": 123, "name": "x"},
    {"code": "GBP", "name": ""},
    {"code": "GBP", "name": "x" * 65},
    {"code": "GBP"},
    {},
])
def test_create_currency_invalid_input(client, payload):
    assert_error(client.post("/api/currencies", json=payload), 400, "VALIDATION_ERROR")


def test_create_currency_non_json_body(client):
    resp = client.post("/api/currencies", data="not json", content_type="text/plain")
    assert_error(resp, 400, "VALIDATION_ERROR")


def test_get_unknown_currency_returns_404(client):
    assert_error(client.get("/api/currencies/XYZ"), 404, "NOT_FOUND")


# ---------- Rates (read) ----------

def test_latest_rates_default_base(client):
    body = client.get("/api/rates").get_json()
    assert body["base"] == "USD"
    assert {r["target"] for r in body["rates"]} == {"EUR", "TRY"}
    assert next(r for r in body["rates"] if r["target"] == "TRY")["rate"] == 34.52


def test_latest_rates_unknown_base(client):
    assert_error(client.get("/api/rates?base=XYZ"), 404, "NOT_FOUND")


def test_get_single_rate_lowercase_url(client):
    resp = client.get("/api/rates/usd/try")
    assert resp.status_code == 200
    assert resp.get_json()["rate"] == 34.52


def test_get_rate_same_currency_returns_400(client):
    assert_error(client.get("/api/rates/USD/USD"), 400, "VALIDATION_ERROR")


def test_get_rate_pair_without_data_returns_404(client):
    assert_error(client.get("/api/rates/TRY/USD"), 404, "NOT_FOUND")


def test_history_all(client):
    body = client.get("/api/rates/USD/TRY/history").get_json()
    assert body["count"] == 3
    assert [r["rate"] for r in body["history"]] == [34.10, 34.25, 34.52]  # eskiden yeniye


def test_history_with_date_filter(client):
    today = datetime.now(timezone.utc).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    body = client.get(f"/api/rates/USD/TRY/history?from={yesterday}&to={today.isoformat()}").get_json()
    assert [r["rate"] for r in body["history"]] == [34.25, 34.52]


@pytest.mark.parametrize("query", ["from=not-a-date", "to=2026-13-40", "from=2026-12-05&to=2026-12-01"])
def test_history_invalid_params(client, query):
    assert_error(client.get(f"/api/rates/USD/TRY/history?{query}"), 400, "VALIDATION_ERROR")


# ---------- Rates (write) ----------

def test_create_rate_saves_and_publishes(client, published):
    resp = client.post("/api/rates", json={"base": "USD", "target": "TRY", "rate": 35.01})
    assert resp.status_code == 201
    rate = resp.get_json()
    assert rate["base"] == "USD" and rate["target"] == "TRY" and rate["rate"] == 35.01
    assert rate["timestamp"].endswith("Z")
    assert resp.headers["Location"].endswith("/api/rates/USD/TRY")

    # Published to the Messaging layer exactly once
    assert published == [rate]
    # Saved via the Data layer: the latest rate changed
    assert client.get("/api/rates/USD/TRY").get_json()["rate"] == 35.01


@pytest.mark.parametrize("payload", [
    {"base": "USD", "target": "TRY", "rate": -1},
    {"base": "USD", "target": "TRY", "rate": 0},
    {"base": "USD", "target": "TRY", "rate": "35"},
    {"base": "USD", "target": "TRY", "rate": True},
    {"base": "USD", "target": "TRY", "rate": 1e12},
    {"base": "USD", "target": "USD", "rate": 1},
    {"base": "USD", "rate": 1},
])
def test_create_rate_invalid_input(client, published, payload):
    assert_error(client.post("/api/rates", json=payload), 400, "VALIDATION_ERROR")
    assert published == []  # an invalid request must not publish anything


def test_create_rate_unknown_currency(client, published):
    assert_error(client.post("/api/rates", json={"base": "USD", "target": "XYZ", "rate": 1}), 404, "NOT_FOUND")
    assert published == []


def test_create_rate_publish_failure_still_succeeds(client):
    def broken_publisher(rate):
        raise ConnectionError("Redis is down")

    dependencies.set_publisher(broken_publisher)
    resp = client.post("/api/rates", json={"base": "USD", "target": "EUR", "rate": 0.96})
    assert resp.status_code == 201
    assert client.get("/api/rates/USD/EUR").get_json()["rate"] == 0.96


# ---------- General error handling ----------

def test_unknown_route_returns_json_404(client):
    assert_error(client.get("/api/does-not-exist"), 404, "NOT_FOUND")


def test_wrong_method_returns_json_405(client):
    assert_error(client.delete("/api/currencies"), 405, "METHOD_NOT_ALLOWED")


def test_unexpected_error_returns_json_500(client):
    class BrokenRepo(MockRepository):
        def list_currencies(self):
            raise RuntimeError("db exploded")

    dependencies.set_repository(BrokenRepo())
    assert_error(client.get("/api/currencies"), 500, "INTERNAL_ERROR")


def test_history_limit_returns_latest_points(client):
    body = client.get("/api/rates/USD/TRY/history?limit=2").get_json()
    assert body["count"] == 2 and body["truncated"] is True
    assert [r["rate"] for r in body["history"]] == [34.25, 34.52]  # latest 2 points, oldest first


@pytest.mark.parametrize("limit", ["0", "-1", "abc", "5001"])
def test_history_invalid_limit(client, limit):
    assert_error(client.get(f"/api/rates/USD/TRY/history?limit={limit}"), 400, "VALIDATION_ERROR")
