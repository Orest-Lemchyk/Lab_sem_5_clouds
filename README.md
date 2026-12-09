# Serverless-конвеєр для IoT-датчиків в AWS

Лабораторні роботи з хмарних систем. **Лаб. 3** (обов'язкові завдання 1–4): емулятор датчиків → HTTP-приймач → черга → serverless-обробники → реляційна БД → API історії вимірювань.

## Публічна адреса приймача

https://6y4d0o83h3.execute-api.eu-north-1.amazonaws.com

Вимірювання приймає `POST /measurements` за цією адресою, історію віддає `GET /sensors/{sensor_id}/history`. Адресу після розгортання дає `terraform -chdir=terraform output -raw api_url`. Після `terraform destroy` сервіс недоступний.

## Архітектура (AWS, регіон eu-north-1)

```
emulator ──POST /measurements──▶ API Gateway ──▶ Lambda ingest ──▶ SQS ──▶ Lambda processor ──▶ RDS MySQL
                                                                     │                              ▲
                                                                     └─ (3 невдачі) ─▶ DLQ          │
client ──GET /sensors/{id}/history──▶ API Gateway ──▶ Lambda history ────────────────────────────────┘
```

| Ресурс | Призначення |
|--------|-------------|
| API Gateway HTTP API | Єдина публічна точка входу: `POST /measurements`, `GET /sensors/{sensor_id}/history`, `GET /stats` |
| Lambda `ingest` | Перевіряє ключ і схему, кладе повідомлення в чергу, відповідає 202 |
| SQS + DLQ | Буфер між прийомом і обробкою; після 3 невдалих спроб повідомлення йде в чергу недоставлених |
| Lambda `processor` | Обробка за типом датчика, виявлення аномалій, ідемпотентний запис у БД |
| RDS MySQL (`db.t3.micro`) | Таблиця `measurements`, без публічної адреси |
| Lambda `history` | Читання історії та статистики |
| IAM, CloudWatch Logs | Мінімальні права, логи функцій |

Докладніше: `docs/ARCHITECTURE.md`, `docs/INGEST.md`, `docs/PROCESSING.md`, `docs/DATA.md`.

## Структура проєкту

```
.
├── emulator/
│   ├── emulator.py              Емулятор трьох датчиків (інтервал 20–100 мс)
│   ├── mock_receiver.py         Локальний приймач для тестів
│   ├── Dockerfile
│   ├── requirements.txt
│   └── README.md                Конфігурація та запуск
├── functions/
│   ├── src/                     Код Lambda: ingest.py, processor.py, history.py, common/
│   ├── tests/                   Автотести
│   ├── build.py                 Збирає functions/build (код + залежності для Lambda)
│   └── requirements.txt
├── terraform/
│   ├── versions.tf              Провайдери
│   ├── variables.tf             Змінні
│   ├── main.tf                  VPC-дані, RDS, SQS, IAM, Lambda, API Gateway
│   ├── outputs.tf               Адреса API, черги, бази, назви функцій
│   ├── terraform.tfvars         Секрети (не потрапляє в git)
│   └── terraform.tfvars.example
├── db/init.sql                  Схема таблиці measurements
├── docs/                        ARCHITECTURE.md, INGEST.md, PROCESSING.md, DATA.md
├── compose.yaml                 Локально: емулятор + тестовий приймач (профіль test: MySQL)
├── requirements.txt             Залежності для локальної розробки й тестів
├── .env                         Локальні змінні (не потрапляє в git)
├── .env.example
└── README.md
```

## Локальний запуск емулятора

Потрібен Docker.

```bash
docker compose up --build
```

Піднімається тестовий приймач і емулятор на 30 секунд; у журналі видно `sent` / `errors` / `dropped`. Змінні беруться з `.env`. Без Docker: `emulator/README.md`.

## Тести

```bash
pip install -r requirements.txt
cd functions
python -m pytest
```

Тести з БД вмикаються, якщо задати `TEST_DB_HOST`, `TEST_DB_USER`, `TEST_DB_PASSWORD`, `TEST_DB_NAME` (MySQL можна підняти командою `docker compose --profile test up -d db`).

## Розгортання в AWS

Потрібні: AWS CLI (`aws configure`), Terraform, Python 3.

```bash
cd functions
python build.py
cd ../terraform
terraform init
terraform apply
```

`terraform.tfvars` уже містить ключ API і пароль бази (ті самі значення, що в `.env`). Після `apply` впишіть адресу в `.env`:

```
API_URL=<значення terraform output -raw api_url>
```

## Перевірка

Емулятор проти AWS (змінні читаються з `.env`):

```bash
cd emulator
pip install -r requirements.txt
python emulator.py
```

Тривалість (300 с) задає `DURATION_SEC` у `.env`. Потім:

```bash
curl -H "x-api-key: КЛЮЧ_З_.env" "АДРЕСА/stats"
curl -H "x-api-key: КЛЮЧ_З_.env" "АДРЕСА/sensors/temp-01/history?limit=5"
aws logs tail /aws/lambda/sensors-lab-processor --since 10m
```

## Видалення ресурсів

```bash
cd terraform
terraform destroy
```

RDS і Lambda у VPC платні, тому ресурси слід видаляти одразу після тестів і захисту.

## Безпека

- Секрети не зберігаються в коді та репозиторії: `.env`, `terraform.tfvars`, `*.tfstate` та `.terraform/` у `.gitignore`.
- Доступ до API за ключем у заголовку `x-api-key`.
- База не має публічної адреси; порт 3306 відкритий лише для security group функцій.
- IAM: `ingest` лише надсилає в чергу, `processor` лише читає з черги.
