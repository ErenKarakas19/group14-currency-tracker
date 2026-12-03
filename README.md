# Group 14 — Real-Time Currency Tracking Application

SENG 315 Homework II — REST (Flask) · Redis Pub/Sub · SQLAlchemy

## Katmanlar
| Klasör | Katman | Sorumlu |
|---|---|---|
| `app/data/` | Data (SQLAlchemy + PostgreSQL) | Nedim Ulaç Soyyiğit |
| `app/api/` | API (REST, Flask) | Eren Karakaş |
| `app/messaging/` | Messaging (Redis Pub/Sub + SSE) + UI | Yağız Mahir Yiğit |
| `static/` | UI | Yağız Mahir Yiğit |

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
