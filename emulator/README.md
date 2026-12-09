# Емулятор датчиків

Три датчики (температура, вологість, освітленість), кожен шле вимірювання у свій інтервал 20–100 мс.

## Конфігурація (змінні середовища)

| Змінна | За замовчуванням | Опис |
|---|---|---|
| `API_URL` | обов'язкова | база адреси, вимірювання шлються на `API_URL/measurements` |
| `API_KEY` | обов'язкова | значення заголовка `x-api-key` |
| `TEMPERATURE_INTERVAL_MS` | 50 | інтервал 20–100 |
| `HUMIDITY_INTERVAL_MS` | 70 | інтервал 20–100 |
| `LIGHT_INTERVAL_MS` | 100 | інтервал 20–100 |
| `DURATION_SEC` | без обмеження | тривалість роботи |
| `ANOMALY_RATE` | 0.005 | частка викидів |
| `WORKERS` | 16 | потоки відправки |
| `MAX_IN_FLIGHT` | 200 | максимум запитів у польоті |
| `REQUEST_TIMEOUT_SEC` | 5 | таймаут запиту |
| `LOG_INTERVAL_SEC` | 5 | період журналу лічильників |

Змінні читаються з `.env` (у папці `emulator` або в корені проєкту), уже наявного в репозиторії; змінні середовища мають пріоритет.

## Локальний запуск проти тестового приймача

Змінні читаються з `.env` у корені проєкту, тому нічого вручну вказувати не треба. `API_URL` у `.env` має бути `https://6y4d0o83h3.execute-api.eu-north-1.amazonaws.com`.

Термінал 1:

```powershell
cd emulator
pip install -r requirements.txt
python mock_receiver.py
```

Термінал 2:

```powershell
cd emulator
python emulator.py
```

Те саме в Docker з кореня проєкту: `docker compose up --build`.

## Запуск проти AWS

Після `terraform apply` впишіть у `.env` значення `terraform -chdir=terraform output -raw api_url` як `API_URL`, потім:

```powershell
cd emulator
python emulator.py
```

## Docker

```powershell
docker build -t sensor-emulator emulator
docker run --rm --env-file .env -e API_URL=https://xxxx.execute-api.eu-north-1.amazonaws.com sensor-emulator
```

Для локального приймача на хості: `-e API_URL=http://host.docker.internal:8080`.

## Журнал

Раз на `LOG_INTERVAL_SEC` для кожного датчика і в підсумку: `sent` (успішно прийнято), `errors` (помилки/таймаути), `dropped` (пропущено через ліміт запитів у польоті). Код виходу: 0 — без помилок, 1 — були помилки, 2 — невірна конфігурація.
