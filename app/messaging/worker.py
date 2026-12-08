"""Rate producer (worker): periodically fetches rates and sends them to POST /api/rates.

Flow: worker -> POST /api/rates -> saved to DB -> Redis PUBLISH -> SSE -> UI

The list of target currencies is read from GET /api/currencies every round, so a
currency added through the UI gets live rates from the next round on. A code that
Frankfurter does not support is skipped.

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
TARGETS = ["TRY", "EUR", "GBP", "JPY"]   # used only if the API cannot be reached at startup
JITTER = 0.003                     # ±%0.3
REFRESH_SECONDS = 60 * 60          # refresh real rates once an hour

# Approximate starting values, used only if the very first fetch fails
# (ECB rates of 2026-12-04, rounded)
FALLBACK = {"TRY": 50.9, "EUR": 0.92, "GBP": 0.77, "JPY": 161.0}

_thread = None
_thread_lock = threading.Lock()


def fetch_real_rates(codes):
    """Fetches real USD-based rates for `codes` from Frankfurter; returns None on failure."""
    codes = [c for c in codes if c != BASE]
    if not codes:
        return {}
    try:
        r = requests.get(FX_URL, params={"from": BASE, "to": ",".join(codes)}, timeout=5)
        r.raise_for_status()
        rates = r.json()["rates"]
        log.info("Fetched real rates: %s", rates)
        return {c: float(rates[c]) for c in codes if c in rates} or None
    except (requests.RequestException, KeyError, ValueError) as e:
        log.warning("Could not fetch real rates (%s)", e)
        return None


UNSUPPORTED = object()             # marker: Frankfurter does not know this code


def fetch_new_rate(code):
    """Fetches the real rate of one new currency.

    Returns the rate, UNSUPPORTED if Frankfurter rejects the code (4xx), or None
    on a temporary problem (network error, 5xx) so it is retried next round.
    """
    try:
        r = requests.get(FX_URL, params={"from": BASE, "to": code}, timeout=5)
        if 400 <= r.status_code < 500:
            return UNSUPPORTED
        r.raise_for_status()
        rate = r.json()["rates"].get(code)
        return float(rate) if rate is not None else UNSUPPORTED
    except (requests.RequestException, KeyError, ValueError) as e:
        log.warning("Could not fetch rate for %s (%s)", code, e)
        return None


def fetch_targets(api_url: str):
    """Returns the currency codes from GET /api/currencies (without BASE), or None on failure."""
    try:
        r = requests.get(f"{api_url}/api/currencies", timeout=5)
        r.raise_for_status()
        return [c["code"] for c in r.json() if c.get("code") and c["code"] != BASE]
    except (requests.RequestException, KeyError, ValueError, TypeError) as e:
        log.warning("Could not read currencies from the API (%s)", e)
        return None


def sync_targets(api_url: str, real: dict, unsupported: set, targets=None) -> None:
    """Brings `real` in line with the currencies in the API.

    New codes get their real rate right away; unsupported ones are remembered and
    skipped; removed codes are dropped. If the API cannot be reached, nothing changes.
    """
    targets = fetch_targets(api_url) if targets is None else targets
    if targets is None:
        return
    for code in list(real):
        if code not in targets:
            del real[code]
    for code in targets:
        if code in real or code in unsupported:
            continue
        rate = fetch_new_rate(code)
        if rate is UNSUPPORTED:
            unsupported.add(code)
            log.info("Skipping %s: not supported by Frankfurter", code)
        elif rate is None:
            if code in FALLBACK:       # known code, temporary failure: start from fallback
                real[code] = FALLBACK[code]
        else:
            real[code] = rate
            log.info("Added %s/%s = %s", BASE, code, rate)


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
    real, unsupported = {}, set()
    targets = fetch_targets(api_url)
    if targets is None:
        log.warning("API not reachable yet; starting with the default currencies")
        targets = list(TARGETS)
    fresh = fetch_real_rates(targets)
    if fresh is None:
        log.warning("Starting with fallback values")
        fresh = {c: FALLBACK[c] for c in targets if c in FALLBACK}
    real.update(fresh)
    last_refresh = time.monotonic()
    current = {}                       # last simulated value per target
    while not stop.is_set():
        try:
            sync_targets(api_url, real, unsupported)
            if time.monotonic() - last_refresh >= REFRESH_SECONDS:
                fresh = fetch_real_rates(list(real))
                if fresh:            # on failure keep the last known rates (no jump)
                    real.update(fresh)
                last_refresh = time.monotonic()
            for target, value in list(real.items()):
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
