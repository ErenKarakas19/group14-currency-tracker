"""Kur üretici (worker): periyodik olarak kur çeker ve POST /api/rates'e gönderir.

Akış: worker -> POST /api/rates -> DB'ye kayıt -> Redis PUBLISH -> SSE -> UI

Gerçek kurlar (Frankfurter / ECB) iş günü başına bir kez yayınlandığı için,
demo sırasında değişimi görebilmek adına varsayılan olarak gerçek kurun
etrafında küçük bir SİMÜLE dalgalanma (±%0.3) eklenir. Kapatmak için:
--no-jitter (CLI) veya WORKER_JITTER=0 (env).

İki çalıştırma şekli:
    python -m app.messaging.worker --interval 5        # ayrı process (lokal demo)
    start_background_worker()                          # uygulama içinden, daemon thread

Ortam değişkenleri:
    API_URL          API adresi            (varsayılan http://localhost:5001)
    WORKER_INTERVAL  turlar arası saniye   (varsayılan 45)
    WORKER_JITTER    1 = simüle dalgalanma (varsayılan 1)
"""
import argparse
import logging
import os
import random
import threading
import time

import requests

log = logging.getLogger("worker")

FX_URL = "https://api.frankfurter.app/latest"
BASE = "USD"
TARGETS = ["TRY", "EUR", "GBP", "JPY"]
JITTER = 0.003                     # ±%0.3
REFRESH_SECONDS = 60 * 60          # gerçek kurları saatte bir tazele

# İnternet/kaynak yoksa kullanılacak yaklaşık başlangıç değerleri
FALLBACK = {"TRY": 34.5, "EUR": 0.95, "GBP": 0.79, "JPY": 150.0}

_thread = None
_thread_lock = threading.Lock()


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


def simulate(real: float) -> float:
    """Gerçek kurun etrafında ±%0.3 simüle dalgalanma.

    Her seferinde gerçek değere göre hesaplanır, yani zamanla gerçek kurdan
    uzaklaşmaz (random walk değil).
    """
    return real * (1 + random.uniform(-JITTER, JITTER))


def post_rate(api_url: str, target: str, rate: float) -> None:
    payload = {"base": BASE, "target": target, "rate": round(rate, 6)}
    try:
        r = requests.post(f"{api_url}/api/rates", json=payload, timeout=5)
        if r.status_code == 201:
            log.info("Posted %s/%s = %s", BASE, target, payload["rate"])
        else:
            log.warning("API rejected %s: %s %s", payload, r.status_code, r.text[:200])
    except requests.RequestException as e:
        log.error("API unreachable: %s", e)


def run(api_url: str, interval: float, use_jitter: bool, stop: threading.Event = None) -> None:
    """Ana döngü. `stop` set edilene kadar (ya da sonsuza dek) çalışır."""
    stop = stop or threading.Event()
    real = fetch_real_rates()
    last_refresh = time.monotonic()
    while not stop.is_set():
        try:
            if time.monotonic() - last_refresh >= REFRESH_SECONDS:
                real.update(fetch_real_rates())
                last_refresh = time.monotonic()
            for target, value in real.items():
                post_rate(api_url, target, simulate(value) if use_jitter else value)
        except Exception:                      # thread hiçbir hatada ölmesin
            log.exception("Worker round failed; will retry next round")
        stop.wait(interval)


def _env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


def start_background_worker(api_url: str = None, interval: float = None,
                            use_jitter: bool = None, startup_delay: float = 5.0):
    """Worker'ı uygulama process'i içinde daemon thread olarak başlatır.

    Aynı process içinde birden fazla çağrılırsa yalnızca bir thread başlatır.
    Not: gunicorn birden fazla worker process ile çalışırsa her process kendi
    thread'ini başlatır; bu yüzden --workers 1 kullanın.

    Döndürür: çalışan threading.Thread
    """
    global _thread
    api_url = (api_url or os.getenv("API_URL", "http://localhost:5001")).rstrip("/")
    interval = float(interval if interval is not None else os.getenv("WORKER_INTERVAL", "45"))
    use_jitter = _env_bool("WORKER_JITTER", True) if use_jitter is None else use_jitter

    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return _thread

        def target():
            time.sleep(startup_delay)          # sunucunun dinlemeye başlamasını bekle
            log.info("Background worker started -> %s/api/rates every %ss (jitter=%s)",
                     api_url, interval, use_jitter)
            run(api_url, interval, use_jitter)

        _thread = threading.Thread(target=target, name="rate-worker", daemon=True)
        _thread.start()
        return _thread


def main():
    parser = argparse.ArgumentParser(description="Currency rate producer")
    parser.add_argument("--interval", type=float, default=5.0, help="seconds between rounds (default 5)")
    parser.add_argument("--no-jitter", action="store_true", help="send real rates only")
    parser.add_argument("--api-url", default=os.getenv("API_URL", "http://localhost:5001"))
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    log.info("Worker started -> %s/api/rates every %ss", args.api_url, args.interval)
    run(args.api_url.rstrip("/"), args.interval, use_jitter=not args.no_jitter)


if __name__ == "__main__":
    main()
