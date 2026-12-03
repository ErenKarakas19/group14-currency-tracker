"""Kur üretici (worker): periyodik olarak kur çeker ve POST /api/rates'e gönderir.

Akış: worker -> POST /api/rates -> DB'ye kayıt -> Redis PUBLISH -> SSE -> UI

Gerçek kurlar (Frankfurter / ECB) günde bir değiştiği için, demo sırasında
değişimi görebilmek adına varsayılan olarak gerçek kurun üzerine küçük
rastgele dalgalanma eklenir. Sadece gerçek veriyi göndermek için: --no-jitter

Çalıştırma:
    python -m app.messaging.worker                 # her 5 sn
    python -m app.messaging.worker --interval 10 --no-jitter
"""
import argparse
import logging
import os
import random
import time
from datetime import datetime, timezone

import requests

log = logging.getLogger("worker")

API_URL = os.getenv("API_URL", "http://localhost:5001")
FX_URL = "https://api.frankfurter.app/latest"
BASE = "USD"
TARGETS = ["TRY", "EUR", "GBP", "JPY"]

# İnternet/kaynak yoksa kullanılacak yaklaşık başlangıç değerleri
FALLBACK = {"TRY": 34.5, "EUR": 0.95, "GBP": 0.79, "JPY": 150.0}


def fetch_real_rates() -> dict:
    """Frankfurter'dan USD bazlı gerçek kurları çeker; olmazsa FALLBACK döner."""
    try:
        r = requests.get(FX_URL, params={"from": BASE, "to": ",".join(TARGETS)}, timeout=5)
        r.raise_for_status()
        rates = r.json()["rates"]
        log.info("Fetched real rates: %s", rates)
        return {t: float(rates[t]) for t in TARGETS if t in rates} or dict(FALLBACK)
    except (requests.RequestException, KeyError, ValueError) as e:
        log.warning("Could not fetch real rates (%s); using fallback values", e)
        return dict(FALLBACK)


def jitter(value: float) -> float:
    """±%0.3 civarı küçük dalgalanma."""
    return value * (1 + random.uniform(-0.003, 0.003))


def post_rate(target: str, rate: float) -> None:
    payload = {"base": BASE, "target": target, "rate": round(rate, 6)}
    try:
        r = requests.post(f"{API_URL}/api/rates", json=payload, timeout=5)
        if r.status_code == 201:
            log.info("Posted %s/%s = %s", BASE, target, payload["rate"])
        else:
            log.warning("API rejected %s: %s %s", payload, r.status_code, r.text[:200])
    except requests.RequestException as e:
        log.error("API unreachable: %s", e)


def run(interval: float, use_jitter: bool, refresh_every: int = 60) -> None:
    current = fetch_real_rates()
    tick = 0
    while True:
        tick += 1
        if tick % refresh_every == 0:          # arada bir gerçek veriyi tazele
            current.update(fetch_real_rates())
        for target, value in current.items():
            if use_jitter:
                value = jitter(value)
                current[target] = value
            post_rate(target, value)
        time.sleep(interval)


def main():
    parser = argparse.ArgumentParser(description="Currency rate producer")
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between rounds")
    parser.add_argument("--no-jitter", action="store_true", help="send real rates only")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log.info("Worker started at %s -> %s/api/rates", datetime.now(timezone.utc).isoformat(), API_URL)
    run(args.interval, use_jitter=not args.no_jitter)


if __name__ == "__main__":
    main()
