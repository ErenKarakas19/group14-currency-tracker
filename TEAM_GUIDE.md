# Group 14 — Ekip Rehberi

Teslim: **8 Aralık 23:59** · Sunum: 9–10 Aralık (sıra rastgele, iki gün de hazır olun)

| Katman | Sorumlu | Klasör |
|---|---|---|
| API (REST, Flask) | Eren Karakaş | `app/api/` |
| Data (SQLAlchemy + PostgreSQL) | Nedim Ulaç Soyyiğit | `app/data/` |
| Messaging (Redis Pub/Sub + SSE) + UI | Yağız Mahir Yiğit | `app/messaging/`, `static/` |

> Not: Her katmanın commit'leri **o katmanın sahibinden** gelmeli (bireysel not repo aktivitesine göre). Rapor metnini herkes kendisi yazar (AI ile yazılmaz).

## 0. Herkes — Kurulum ve çalışma düzeni
1. Repoyu clone'la, ortamı kur, `http://localhost:5001/health` → `ok/ok` gör.
2. Kendi branch'ini aç: `feature/api-layer`, `feature/data-layer`, `feature/messaging-layer`.
3. Küçük ve sık commit at, push et, `main`'e **Pull Request** aç; bir başkası onaylasın.
4. Her gün başında `main`'i kendi branch'ine çek (`git pull origin main`).

## Ortak sözleşme
```python
# app/data/repository.py  (Data)
list_currencies() -> list[dict]
get_currency(code: str) -> dict | None
create_currency(code: str, name: str) -> dict
get_latest_rates(base: str) -> list[dict]
get_rate(base: str, target: str) -> dict | None
get_history(base: str, target: str, start=None, end=None) -> list[dict]
add_rate(base: str, target: str, rate: float) -> dict

# app/messaging/publisher.py  (Messaging)
publish_rate_update(rate: dict) -> None      # kanal: "rates.updated"

# app/messaging/stream.py  (Messaging)
stream_bp   # Blueprint → GET /api/stream (SSE)

# app/api/routes.py  (API)
api_bp      # Blueprint → /api/...
```
Para birimi nesnesi: `{"code": "USD", "name": "US Dollar"}`
Kur nesnesi: `{"base": "USD", "target": "TRY", "rate": 34.52, "timestamp": "2026-12-03T13:00:00Z"}`

Notlar (Data):
- Kodlar API'ye her zaman BÜYÜK harf ve doğrulanmış gelir; validation API'de yapılıyor.
- `get_history` içindeki `start`/`end` değerleri UTC `datetime` nesnesidir (veya None); sonuç eskiden yeniye sıralı olmalı.
- `get_latest_rates(base)`: o baz için her hedef para biriminin en son kuru, hedef koduna göre sıralı.
- `rate` float olarak dönmeli (Numeric -> float), `timestamp` ISO 8601 + "Z".
- Referans davranış için `app/api/mocks.py` (MockRepository) aynı sözleşmeyi uygular.

## 1. Data — Nedim Ulaç Soyyiğit (öncelikli, hedef: 4 Aralık akşamı)
1. `app/data/db.py` — `engine`, `SessionLocal`, `Base` (DeclarativeBase), `init_db()` (tabloları oluşturur).
2. `app/data/models.py`
   - `Currency`: id, code (3 harf, unique), name, created_at
   - `ExchangeRate`: id, base_currency_id (FK), target_currency_id (FK), rate (Numeric), timestamp (index)
   - İlişki: Currency 1–N ExchangeRate; kısıtlar: rate > 0, base ≠ target
3. `app/data/repository.py` — sözleşmedeki 7 fonksiyon; dict döndürür, session'ı kendisi açıp kapatır.
4. `app/data/seed.py` — USD, EUR, TRY, GBP, JPY + birkaç günlük örnek kur geçmişi.
5. `tests/test_data.py` — SQLite in-memory ile CRUD ve kısıt testleri.
6. Rapor: ER/entity açıklaması, ORM init + sorgu kod parçası.

### Data katmanı — yayın (Render) için zorunlu kurallar
Uygulama Render'da gunicorn ile, birden fazla thread'de ve uyuyup uyanan bir ortamda çalışacak. Bu kurallara uyulmazsa lokalde çalışıp yayında bozulur.

1. **Bağlantı adresi koda yazılmaz.** Engine her zaman `Config.DATABASE_URL`'den oluşturulur (`from app.config import Config`). Render'ın verdiği `postgres://` adresi `config.py` içinde otomatik düzeltiliyor.
2. **Engine ayarı:** `create_engine(Config.DATABASE_URL, pool_pre_ping=True, pool_size=5, max_overflow=5)`. `pool_pre_ping` uyku sonrası kopan bağlantıları yeniler. SQLite URL'sinde pool parametreleri verilmez.
3. **Session:** Global/paylaşılan session yok. Her repository fonksiyonu kendi session'ını açar ve kapatır (`with SessionLocal() as session:` + `session.commit()`; hata olursa rollback).
4. **`init_db()` idempotent olmalı:** `Base.metadata.create_all(engine)` + tablo boşsa örnek veri (seed). Uygulama her başladığında `create_app()` bunu otomatik çağırıyor; ikinci çalıştırmada veri **tekrar eklenmemeli**.
5. **Modeller ve kısıtlar:**
   - `Currency.code`: `String(3)`, unique, not null · `name`: `String(64)`, not null
   - `ExchangeRate.rate`: `Numeric(18, 6)`, not null · `timestamp`: `DateTime(timezone=True)`, not null, varsayılan UTC şimdi
   - `CheckConstraint("rate > 0")`, `CheckConstraint("base_currency_id <> target_currency_id")`
   - Index: `(base_currency_id, target_currency_id, timestamp)` — geçmiş ve son kur sorguları için
6. **Zaman hep UTC.** Dönerken ISO 8601 + `Z` (`2026-12-03T13:00:00Z`). SQLite tz bilgisini kaybeder; tz'siz gelen değeri UTC kabul et.
7. **Sadece standart SQL tipleri** (JSONB, ARRAY vb. yok): testler SQLite in-memory ile, yayın PostgreSQL ile çalışacak.
8. **N+1 sorgu yok:** `get_latest_rates` tek sorguda (her hedef için max timestamp alt sorgusu) yapılmalı.
9. **Testler:** `tests/test_data.py` — SQLite in-memory ile CRUD, kısıt ihlali (negatif kur, aynı base/target, tekrar eden kod) ve `init_db()`'nin iki kez çalıştırılınca veri çoğaltmadığı.

## 2. API — Eren Karakaş
1. `app/api/routes.py` (`api_bp`):
   - `GET /api/currencies` · `POST /api/currencies`
   - `GET /api/rates?base=USD` (güncel kurlar)
   - `GET /api/rates/<base>/<target>` (tek parite)
   - `GET /api/rates/<base>/<target>/history?from=&to=`
   - `POST /api/rates` → validate → `add_rate()` → `publish_rate_update()` → 201
2. `app/api/validation.py` — kod `^[A-Z]{3}$`, rate pozitif sayı, base ≠ target, tarih ISO formatı.
3. `app/api/errors.py` — 400/404/409/500 için tek tip JSON hata: `{"error": {"code": ..., "message": ...}}`.
4. `create_app()` içinde blueprint'leri kaydet, `init_db()` çağır.
5. `tests/test_api.py` (Flask test client) + `postman/` klasörüne Postman koleksiyonu.
6. Deploy (Flask + Postgres + Redis destekleyen bir platform) ve 1 dk Postman videosu.
7. Rapor: endpoint tablosu, örnek request/response, Sample Workflow, Deployment.

## 3. Messaging + UI — Yağız Mahir Yiğit
1. `app/messaging/redis_client.py` — `get_redis()` (REDIS_URL'den).
2. `app/messaging/publisher.py` — `publish_rate_update()`; Redis kapalıysa logla, API'yi çökertme.
3. `app/messaging/stream.py` — `stream_bp`, `GET /api/stream`: Redis'e subscribe olur, mesajları `text/event-stream` olarak tarayıcıya iletir (+ heartbeat).
4. `app/messaging/worker.py` — periyodik olarak harici bir kur API'sinden gerçek kur çeker ve `POST /api/rates`'e gönderir (uçtan uca akış).
5. `static/index.html`, `app.js`, `style.css`:
   - Güncel kur tablosu (`GET /api/rates`)
   - Geçmiş grafiği (`/history`)
   - Kur ekleme formu (`POST /api/rates`) + hata mesajı gösterimi
   - `EventSource('/api/stream')` ile canlı güncelleme (güncellenen satır yanıp sönsün)
6. Test: publish → subscriber mesajı alıyor mu; demo için `docker compose exec redis redis-cli SUBSCRIBE rates.updated`.
7. Rapor: Messaging akışı, UI ekran görüntüleri.

## 4. Son günler — Herkes
- **5 Ara:** Entegrasyon (UI → API → DB + Redis → UI).
- **6 Ara:** Deploy, testler, hata senaryoları.
- **7 Ara:** Rapor (≤10 sayfa), mimari diyagram (açık tema), slaytlar (≤10).
- **8 Ara:** 8 dk prova, ZIP + PDF'ler LMS'e. Dosya adları: `Group-14_Homework_II_Report.pdf`, `Group-14_Homework_II_Presentation.pdf`.
- Herkes diğer katmanları da anlatabilecek kadar bilsin.
