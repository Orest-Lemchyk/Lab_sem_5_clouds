# Дані та історія вимірювань

## Схема

```sql
CREATE TABLE IF NOT EXISTS measurements (
  id BIGINT AUTO_INCREMENT PRIMARY KEY,
  sensor_id VARCHAR(64) NOT NULL,
  sensor_type VARCHAR(16) NOT NULL,
  measured_at DATETIME(6) NOT NULL,
  value DOUBLE NOT NULL,
  unit VARCHAR(16) NOT NULL,
  raw_value DOUBLE NOT NULL,
  raw_unit VARCHAR(16) NOT NULL,
  lat DECIMAL(8,6) NOT NULL,
  lon DECIMAL(9,6) NOT NULL,
  delta DOUBLE NULL,
  is_anomaly TINYINT(1) NOT NULL DEFAULT 0,
  anomaly_reason VARCHAR(64) NULL,
  message_id CHAR(32) NULL,
  created_at DATETIME(6) NOT NULL DEFAULT CURRENT_TIMESTAMP(6),
  UNIQUE KEY uq_sensor_time (sensor_id, measured_at)
);
```

Точний текст — у `functions/src/common/db.py`; таблиця створюється при першому з'єднанні.

## Обґрунтування

- **Одна таблиця, а не по таблиці на тип.** Усі типи мають однакову форму (значення, одиниця, час, місце); різниця лише у правилах обробки. Одна таблиця спрощує запити, індекси й міграції, а новий тип не потребує DDL.
- **Реляційна БД** підходить, бо запити — діапазони за часом для конкретного датчика, а унікальний ключ дає ідемпотентність.
- **Зберігаємо і канонічні, і сирі значення** (`value/unit` та `raw_value/raw_unit`), щоб нічого не втратити при конвертації.
- **Індекс:** `UNIQUE (sensor_id, measured_at)` одночасно забезпечує ідемпотентність і обслуговує запит «датчик + діапазон часу»: пошук за префіксом `sensor_id`, діапазон за `measured_at`, сортування за спаданням читається з індексу без додаткового сортування.

## Історія

`GET {api_url}/sensors/{sensor_id}/history?from=...&to=...&limit=...` з заголовком `x-api-key`.

| Параметр | Опис |
|---|---|
| `from`, `to` | ISO 8601 UTC, необов'язкові, `from ≤ to` |
| `limit` | за замовчуванням 100, максимум 1000 |

Запит:

```
curl -H "x-api-key: $KEY" "$API/sensors/temp-01/history?from=2026-01-01T00:00:00Z&to=2026-01-02T00:00:00Z&limit=2"
```

Відповідь `200`, масив від новішого до старішого:

```
[
  {"sensor_id":"temp-01","sensor_type":"temperature","value":21.7,"unit":"celsius",
   "location":{"lat":50.45,"lon":30.52},"measured_at":"2026-01-01T10:00:02.000000Z",
   "delta":0.2,"is_anomaly":false,"anomaly_reason":null},
  {"sensor_id":"temp-01","sensor_type":"temperature","value":21.5,"unit":"celsius",
   "location":{"lat":50.45,"lon":30.52},"measured_at":"2026-01-01T10:00:00.000000Z",
   "delta":null,"is_anomaly":false,"anomaly_reason":null}
]
```

Помилки: 400 (невалідні параметри), 401 (ключ).

Додатково `GET /stats` повертає по кожному датчику кількість вимірювань, кількість аномалій, час першого й останнього.

## Як функції підключаються до БД

Функції `processor` і `history` розміщені в тому ж VPC, що й RDS, з security group, якій дозволено порт 3306 у security group бази. База не має публічної адреси. Параметри з'єднання передаються змінними середовища (`DB_HOST` береться з Terraform). З'єднання створюється поза обробником і перевикористовується між викликами теплого контейнера (з `ping` і перепідключенням).

## Чому кількість з'єднань обмежує serverless

Кожен паралельний екземпляр Lambda тримає власне з'єднання, а їх кількість росте разом з навантаженням — без обмеження сплеск у чергі породить сотні одночасних з'єднань, тоді як у db.t3.micro ліміт `max_connections` на порядок менший. Тому паралелізм обробника обмежено (`maximum_concurrency = 5`), з'єднання перевикористовуються, а пакетна вставка зменшує кількість запитів. Для більших навантажень наступний крок — RDS Proxy, що мультиплексує з'єднання.
