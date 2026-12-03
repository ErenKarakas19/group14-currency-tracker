"""Temporary in-memory repository with the SAME contract as app/data/repository.py.

Used to develop and test the API layer independently of the Data layer.
Data is not persistent (it is reset when the application restarts).
"""
import threading
from datetime import datetime, timedelta, timezone


def _iso(dt):
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class MockRepository:
    def __init__(self, seed=True):
        self._lock = threading.Lock()
        self._currencies = {}  # code -> dict
        self._rates = []  # list of (datetime, dict)
        if seed:
            self._seed()

    def _seed(self):
        for code, name in [("USD", "US Dollar"), ("EUR", "Euro"), ("TRY", "Turkish Lira"),
                           ("GBP", "British Pound"), ("JPY", "Japanese Yen")]:
            self.create_currency(code, name)
        now = datetime.now(timezone.utc).replace(microsecond=0)
        samples = {("USD", "TRY"): [34.10, 34.25, 34.52], ("USD", "EUR"): [0.94, 0.95, 0.95],
                   ("EUR", "TRY"): [36.20, 36.31, 36.40]}
        for (base, target), values in samples.items():
            for days_ago, value in zip((2, 1, 0), values):
                self._insert(base, target, value, now - timedelta(days=days_ago))

    def _insert(self, base, target, rate, ts):
        item = {"base": base, "target": target, "rate": rate, "timestamp": _iso(ts)}
        self._rates.append((ts, item))
        return item

    # --- Contract functions ---
    def list_currencies(self):
        return sorted(self._currencies.values(), key=lambda c: c["code"])

    def get_currency(self, code):
        return self._currencies.get(code)

    def create_currency(self, code, name):
        with self._lock:
            currency = {"code": code, "name": name}
            self._currencies[code] = currency
            return currency

    def get_latest_rates(self, base):
        latest = {}
        for ts, item in self._rates:
            if item["base"] == base and (item["target"] not in latest or ts >= latest[item["target"]][0]):
                latest[item["target"]] = (ts, item)
        return [item for _, item in sorted(latest.values(), key=lambda x: x[1]["target"])]

    def get_rate(self, base, target):
        history = self.get_history(base, target)
        return history[-1] if history else None

    def get_history(self, base, target, start=None, end=None):
        rows = [
            (ts, item) for ts, item in self._rates
            if item["base"] == base and item["target"] == target
            and (start is None or ts >= start) and (end is None or ts <= end)
        ]
        return [item for _, item in sorted(rows, key=lambda x: x[0])]

    def add_rate(self, base, target, rate):
        with self._lock:
            return self._insert(base, target, rate, datetime.now(timezone.utc))
