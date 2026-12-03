# Group 14: Real-Time Currency Tracking Application

SENG 315 Homework II · REST (Flask) · Redis Pub/Sub · SQLAlchemy

REST-based currency exchange rate management with current rates and historical data.
Redis Pub/Sub broadcasts exchange rate updates to subscribed clients.

## Layers
| Folder | Layer | Owner |
|---|---|---|
| `app/api/` | API (REST, Flask) | Eren Karakaş |
| `app/data/` | Data (SQLAlchemy + PostgreSQL) | Nedim Ulaç Soyyiğit |
| `app/messaging/` | Messaging (Redis Pub/Sub + SSE) | Yağız Mahir Yiğit |
| `static/` | UI | Yağız Mahir Yiğit |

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
