"""Rate producer (worker): periodically fetches rates and sends them to POST /api/rates.

Flow: worker -> POST /api/rates -> saved to DB -> Redis PUBLISH -> SSE -> UI

Real rates (Frankfurter / ECB) are published once per working day, so to make
changes visible during the demo, a small SIMULATED fluctuation (±0.3%) is added
around the real rate by default. To disable it:
--no-jitter (CLI) or WORKER_JITTER=0 (env).

Two ways to run:
    python -m app.messaging.worker --interval 5        # separate process (local demo)
    start_background_worker()                          # inside the app, daemon thread

Environment variables:
    API_URL          API address               (default http://localhost:5001)
    WORKER_INTERVAL  seconds between rounds    (default 45)
    WORKER_JITTER    1 = simulated fluctuation (default 1)
"""
import argparse
import logging
import os
import random
import threading
import time

import requests

log = logging.getLogger("worker")

FX_URL = "https://api.frankfurter.dev/v1/latest"
BASE = "USD"
TARGETS = ["TRY", "EUR", "GBP", "JPY"]
JITTER = 0.003                     # ±%0.3
REFRESH_SECONDS = 60 * 60          # refresh real rates once an hour

# Approximate starting values, used only if the very first fetch fails
# (ECB rates of 2026-12-04, rounded)
FALLBACK = {"TRY": 50.9, "EUR": 0.92, "GBP": 0.77, "JPY": 161.0}

_thread = None
_thread_lock = threading.Lock()


def fetch_real_rates():
    """Fetches real USD-based rates from Frankfurter; returns None on failure."""
    try:
        r = requests.get(FX_URL, params={"from": BASE, "to": ",".join(TARGETS)}, timeout=5)
        r.raise_for_status()
        rates = r.json()["rates"]
        log.info("Fetched real rates: %s", rates)
        return {t: float(rates[t]) for t in TARGETS if t in rates} or None
    except (requests.RequestException, KeyError, ValueError) as e:
        log.warning("Could not fetch real rates (%s)", e)
        return None


STEP = 0.0005                      # max ±0.05% change per round
REVERT = 0.1                       # pull back towards the real rate each round


def simulate(real: float, previous: float = None) -> float:
    """Simulated fluctuation around the real rate.

    Each value is a small step from the previous one (so the chart moves smoothly
    like a real market), pulled back towards the real rate and always kept within
    ±JITTER of it, so it never drifts away over time.
    """
    prev = real if previous is None else previous
    value = prev + (real - prev) * REVERT + real * random.uniform(-STEP, STEP)
    return min(max(value, real * (1 - JITTER)), real * (1 + JITTER))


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
    """Main loop. Runs until `stop` is set (or forever)."""
    stop = stop or threading.Event()
    real = fetch_real_rates()
    if real is None:
        log.warning("Starting with fallback values")
        real = dict(FALLBACK)
    last_refresh = time.monotonic()
    current = {}                       # last simulated value per target
    while not stop.is_set():
        try:
            if time.monotonic() - last_refresh >= REFRESH_SECONDS:
                fresh = fetch_real_rates()
                if fresh:            # on failure keep the last known rates (no jump)
                    real.update(fresh)
                last_refresh = time.monotonic()
            for target, value in real.items():
                rate = simulate(value, current.get(target)) if use_jitter else value
                current[target] = rate
                post_rate(api_url, target, rate)
        except Exception:                      # never let the thread die on an error
            log.exception("Worker round failed; will retry next round")
        stop.wait(interval)


def _env_bool(name: str, default: bool) -> bool:
    return os.getenv(name, "1" if default else "0").strip().lower() in ("1", "true", "yes", "on")


def start_background_worker(api_url: str = None, interval: float = None,
                            use_jitter: bool = None, startup_delay: float = 5.0):
    """Starts the worker as a daemon thread inside the app process.

    If called more than once in the same process, only one thread is started.
    Note: if gunicorn runs multiple worker processes, each process starts its
    own thread, so use --workers 1.

    Returns: the running threading.Thread
    """
    global _thread
    api_url = (api_url or os.getenv("API_URL", "http://localhost:5001")).rstrip("/")
    interval = float(interval if interval is not None else os.getenv("WORKER_INTERVAL", "45"))
    use_jitter = _env_bool("WORKER_JITTER", True) if use_jitter is None else use_jitter

    with _thread_lock:
        if _thread is not None and _thread.is_alive():
            return _thread

        def target():
            time.sleep(startup_delay)          # wait for the server to start listening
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
