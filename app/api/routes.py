"""REST endpoints.

GET    /api/currencies                          List all currencies
POST   /api/currencies                          Create a currency       -> 201 / 400 / 409
GET    /api/currencies/<code>                   Get a single currency   -> 200 / 404
GET    /api/rates?base=USD                      Latest rates for a base currency
GET    /api/rates/<base>/<target>               Latest rate for a currency pair
GET    /api/rates/<base>/<target>/history       Rate history (?from=&to=&limit=)
POST   /api/rates                               Add a rate: save to DB + publish to Redis -> 201
"""
import logging

from flask import Blueprint, jsonify, request, url_for

from .dependencies import get_publisher, get_repository
from .errors import ConflictError, NotFoundError
from .validation import (
    get_json_body,
    validate_currency_code,
    validate_currency_payload,
    validate_history_params,
    validate_limit,
    validate_pair,
    validate_rate_payload,
)

logger = logging.getLogger(__name__)

api_bp = Blueprint("api", __name__, url_prefix="/api")


def _require_currency(repo, code):
    if repo.get_currency(code) is None:
        raise NotFoundError(f"Currency '{code}' not found.", {"code": code})


# ---------- Currencies ----------

@api_bp.get("/currencies")
def list_currencies():
    return jsonify(get_repository().list_currencies())


@api_bp.get("/currencies/<code>")
def get_currency(code):
    code = validate_currency_code(code, "code")
    currency = get_repository().get_currency(code)
    if currency is None:
        raise NotFoundError(f"Currency '{code}' not found.", {"code": code})
    return jsonify(currency)


@api_bp.post("/currencies")
def create_currency():
    data = validate_currency_payload(get_json_body())
    repo = get_repository()
    if repo.get_currency(data["code"]) is not None:
        raise ConflictError(f"Currency '{data['code']}' already exists.", {"code": data["code"]})

    currency = repo.create_currency(data["code"], data["name"])
    location = url_for("api.get_currency", code=currency["code"])
    return jsonify(currency), 201, {"Location": location}


# ---------- Rates ----------

@api_bp.get("/rates")
def latest_rates():
    base = validate_currency_code(request.args.get("base", "USD"), "base")
    repo = get_repository()
    _require_currency(repo, base)
    return jsonify({"base": base, "rates": repo.get_latest_rates(base)})


@api_bp.get("/rates/<base>/<target>")
def get_rate(base, target):
    base, target = validate_pair(base, target)
    repo = get_repository()
    _require_currency(repo, base)
    _require_currency(repo, target)

    rate = repo.get_rate(base, target)
    if rate is None:
        raise NotFoundError(f"No rate found for {base}/{target}.", {"base": base, "target": target})
    return jsonify(rate)


@api_bp.get("/rates/<base>/<target>/history")
def rate_history(base, target):
    base, target = validate_pair(base, target)
    start, end = validate_history_params(request.args)
    limit = validate_limit(request.args.get("limit"))
    repo = get_repository()
    _require_currency(repo, base)
    _require_currency(repo, target)

    history = repo.get_history(base, target, start, end)
    # The worker keeps adding rates, so history grows: return the latest `limit` points (oldest first)
    truncated = len(history) > limit
    history = history[-limit:]
    return jsonify({
        "base": base,
        "target": target,
        "from": request.args.get("from"),
        "to": request.args.get("to"),
        "limit": limit,
        "truncated": truncated,
        "count": len(history),
        "history": history,
    })


@api_bp.post("/rates")
def create_rate():
    """Flow: validate -> save via the Data layer -> publish via the Messaging layer -> 201."""
    data = validate_rate_payload(get_json_body())
    repo = get_repository()
    _require_currency(repo, data["base"])
    _require_currency(repo, data["target"])

    rate = repo.add_rate(data["base"], data["target"], data["rate"])

    # The rate is already saved. If publishing fails the request still succeeds;
    # the error is logged and clients will see the new rate on their next query.
    try:
        get_publisher()(rate)
    except Exception:
        logger.exception("Failed to publish rate update for %s/%s", data["base"], data["target"])

    location = url_for("api.get_rate", base=rate["base"], target=rate["target"])
    return jsonify(rate), 201, {"Location": location}
