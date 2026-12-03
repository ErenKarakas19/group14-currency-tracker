# Group 14 — Real-Time Currency Tracking Application

SENG 315 Homework II — REST (Flask) · Redis Pub/Sub · SQLAlchemy

## Katmanlar
| Klasör | Katman | Sorumlu |
|---|---|---|
| `app/data/` | Data (SQLAlchemy + PostgreSQL) | TBD |
| `app/api/` | API (REST, Flask) | TBD |
| `app/messaging/` | Messaging (Redis Pub/Sub + SSE) | TBD |
| `static/` | UI | Ortak |

## Lokal kurulum
```bash
docker compose up -d
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python run.py
```
Kontrol: http://localhost:5001/health
