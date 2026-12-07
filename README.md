# Group 14: Real-Time Currency Tracking Application

SENG 315 Homework II · REST (Flask) · Redis Pub/Sub · SQLAlchemy

REST-based currency exchange rate management with current rates and historical data.
Redis Pub/Sub broadcasts exchange rate updates to subscribed clients.

**Live site:** https://group14-currency-tracker.onrender.com
(free plan: the first request after a period of inactivity can take up to ~50 seconds)

![Architecture](docs/architecture.png)

## Layers
| Folder | Layer | Owner |
|---|---|---|
| `app/api/` | API (REST, Flask) | Eren Karakaş |
| `app/data/` | Data (SQLAlchemy + PostgreSQL) | Nedim Ulaç Soyyiğit |
| `app/messaging/` | Messaging (Redis Pub/Sub + SSE) | Yağız Mahir Yiğit |
| `static/` | UI | Yağız Mahir Yiğit |

## How it works
1. A client (the web UI, Postman or the background worker) sends `POST /api/rates`.
2. The **API layer** validates the input and returns a unified JSON error if it is invalid.
3. The **Data layer** saves the rate to PostgreSQL through SQLAlchemy.
4. The **Messaging layer** publishes the rate to the Redis channel `rates.updated`.
5. `GET /api/stream` (Server-Sent Events) is subscribed to that channel and pushes the update to every open browser, so the UI updates live.

A background worker fetches real ECB reference rates from the Frankfurter API every 45 seconds.
Because the ECB publishes once per working day, it adds a small simulated fluctuation (±0.3%) so the real-time flow can be demonstrated.

## API endpoints
| Method | Endpoint | Description |
|---|---|---|
| GET | `/health` | Database and Redis connectivity |
| GET | `/api/currencies` | List all currencies |
| POST | `/api/currencies` | Create a currency (201 / 400 / 409) |
| GET | `/api/currencies/<code>` | Get a single currency (200 / 404) |
| GET | `/api/rates?base=USD` | Latest rates for a base currency |
| GET | `/api/rates/<base>/<target>` | Latest rate for a currency pair |
| GET | `/api/rates/<base>/<target>/history?from=&to=&limit=` | Rate history (ISO 8601 dates) |
| POST | `/api/rates` | Add a rate: save to DB and publish to Redis (201) |
| GET | `/api/stream` | Live rate updates (Server-Sent Events) |

All errors use the same format:
```json
{"error": {"code": "VALIDATION_ERROR", "message": "'rate' must be a positive number.", "details": {"field": "rate"}}}
```

## Local setup
Requires Docker Desktop and Python 3.

```bash
docker compose up -d
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
python run.py
```

- UI: http://localhost:5001
- Health check: http://localhost:5001/health
- Optional, live rate producer (separate terminal): `python -m app.messaging.worker`

## Tests
```bash
pytest -v
```
Unit and integration tests for all three layers (SQLite in-memory and fakeredis, no external services needed).

**Postman:** import `postman/Group14_Currency_Tracker.postman_collection.json` and run the collection.
It contains a happy-path flow and error-handling requests (400 / 404 / 405 / 409) with automated tests.
Set the `baseUrl` variable to `http://localhost:5001` to test locally.

## Deployment
Deployed on [Render](https://render.com) with the Blueprint in `render.yaml`:
a Python web service (gunicorn, single process with threads), Render Postgres and Render Key Value (Redis).
Every push to `main` is deployed automatically.
