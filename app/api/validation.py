"""İstek doğrulama (input validation) fonksiyonları.

Her fonksiyon ya temizlenmiş değeri döndürür ya da ValidationError (400) fırlatır.
"""
import math
import re
from datetime import datetime, timedelta, timezone

from flask import request

from .errors import ValidationError

CURRENCY_CODE_RE = re.compile(r"^[A-Z]{3}$")
MAX_NAME_LENGTH = 64
MAX_RATE = 1_000_000_000


def get_json_body():
    """İstek gövdesi geçerli bir JSON nesnesi olmalı."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    return data


def require_fields(data, fields):
    missing = [f for f in fields if f not in data or data[f] is None]
    if missing:
        raise ValidationError(
            f"Missing required field(s): {', '.join(missing)}.", {"missing": missing}
        )


def validate_currency_code(value, field="code"):
    """3 harfli ISO 4217 kodu (USD, EUR, TRY). Küçük harf kabul edilir, büyütülür."""
    if not isinstance(value, str):
        raise ValidationError(f"'{field}' must be a string.", {"field": field})
    code = value.strip().upper()
    if not CURRENCY_CODE_RE.match(code):
        raise ValidationError(
            f"'{field}' must be a 3-letter currency code (e.g. USD).",
            {"field": field, "value": value},
        )
    return code


def validate_pair(base, target):
    base = validate_currency_code(base, "base")
    target = validate_currency_code(target, "target")
    if base == target:
        raise ValidationError(
            "'base' and 'target' must be different currencies.",
            {"base": base, "target": target},
        )
    return base, target


def validate_rate(value, field="rate"):
    """Pozitif, sonlu bir sayı olmalı. bool ve string kabul edilmez."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValidationError(f"'{field}' must be a number.", {"field": field})
    if not math.isfinite(value) or value <= 0:
        raise ValidationError(f"'{field}' must be a positive number.", {"field": field})
    if value > MAX_RATE:
        raise ValidationError(f"'{field}' is unrealistically large.", {"field": field})
    return float(value)


def validate_currency_payload(data):
    require_fields(data, ["code", "name"])
    code = validate_currency_code(data["code"], "code")
    name = data["name"]
    if not isinstance(name, str) or not name.strip():
        raise ValidationError("'name' must be a non-empty string.", {"field": "name"})
    name = name.strip()
    if len(name) > MAX_NAME_LENGTH:
        raise ValidationError(
            f"'name' must be at most {MAX_NAME_LENGTH} characters.", {"field": "name"}
        )
    return {"code": code, "name": name}


def validate_rate_payload(data):
    require_fields(data, ["base", "target", "rate"])
    base, target = validate_pair(data["base"], data["target"])
    rate = validate_rate(data["rate"])
    return {"base": base, "target": target, "rate": rate}


def parse_datetime(value, field, end_of_day=False):
    """ISO 8601 tarih/zaman ('2026-12-01' veya '2026-12-01T10:00:00Z') -> UTC datetime.

    end_of_day=True ise sadece tarih verildiğinde günün sonu alınır
    (?to=2026-12-01 o günün kayıtlarını da kapsasın diye).
    """
    try:
        text = value.strip()
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        raise ValidationError(
            f"'{field}' must be an ISO 8601 date, e.g. 2026-12-01 or 2026-12-01T10:00:00Z.",
            {"field": field, "value": value},
        )
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if end_of_day and len(text) == 10:  # sadece YYYY-MM-DD
        dt = dt + timedelta(days=1) - timedelta(microseconds=1)
    return dt.astimezone(timezone.utc)


def validate_history_params(args):
    """?from=...&to=... sorgu parametreleri (ikisi de isteğe bağlı)."""
    start = parse_datetime(args["from"], "from") if args.get("from") else None
    end = parse_datetime(args["to"], "to", end_of_day=True) if args.get("to") else None
    if start and end and start > end:
        raise ValidationError("'from' must be earlier than 'to'.")
    return start, end
