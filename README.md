# Spotify-like REST API в AWS

Лабораторна робота 1 з хмарних систем: REST API у Docker-контейнері, розгорнутий в AWS за допомогою Terraform (завдання 1 і 2).

## Опис

REST API на **Python (FastAPI)** для музичного сервісу з базою **MySQL 8**. Схема бази відтворює спрощений Spotify: користувачі, артисти, лейбли, альбоми, пісні, плейлисти, підписки та поточне відтворення (`db/init.sql`).

Таблиці створюються автоматично під час старту застосунку, якщо їх ще немає, тому і локальна, і керована база (RDS) готуються без ручних дій.

## Публічна адреса

**http://16.171.36.56:8000/docs**

Адреса тимчасова: IP задачі ECS змінюється при кожному її перезапуску, а після `terraform destroy` сервіс недоступний.

![Swagger UI на публічній адресі](docs/screenshots/13-swagger-aws.png)

## Ендпоінти

| Метод | Шлях | Опис |
|-------|------|------|
| GET | `/health` | Перевірка стану сервісу (не звертається до бази) |
| GET | `/artists` | Список артистів |
| POST | `/artists` | Створити артиста |
| GET | `/albums` | Список альбомів |
| POST | `/albums` | Створити альбом |
| GET | `/songs` | Список пісень з іменами артистів |
| POST | `/songs` | Створити пісню (опційно з `album_id` та `artist_ids`) |

Інтерактивна документація (Swagger UI): `/docs`.

## Архітектура (AWS, регіон eu-north-1)

| Ресурс | Призначення |
|--------|-------------|
| ECR | Приватний реєстр Docker-образу |
| RDS MySQL (`db.t3.micro`) | Керована база без публічної адреси |
| Security group бази | Порт 3306 лише від security group застосунку |
| ECS Fargate | Запуск контейнера з публічною IP |
| IAM-роль задачі | Завантаження образу з ECR і запис логів |
| CloudWatch Logs | Логи застосунку (`/ecs/spotify-lab`) |

Параметри підключення до бази передаються контейнеру через змінні середовища. Пароль задається у `terraform/terraform.tfvars`, який не комітиться.

Регіон `eu-north-1` обрано тому, що в обліковому записі інші регіони були недоступні через політику організації AWS. Змінити його можна у `terraform/variables.tf`.

## Структура проєкту

```
.
├── app/
│   └── main.py                   FastAPI-застосунок
├── db/
│   └── init.sql                  Схема бази даних
├── terraform/
│   ├── versions.tf               Провайдер AWS
│   ├── variables.tf              Змінні (регіон, база, пароль)
│   ├── main.tf                   ECR, RDS, security groups, ECS Fargate
│   ├── outputs.tf                Адреса реєстру, бази, назви кластера і сервісу
│   └── terraform.tfvars.example  Приклад змінних
├── docs/
│   └── screenshots/              Скріншоти до звіту
├── Dockerfile                    Образ застосунку
├── compose.yaml                  Локальний запуск: застосунок + MySQL
├── requirements.txt
├── .env.example                  Приклад змінних для локального запуску
└── README.md
```

## Локальний запуск

Потрібен Docker.

```bash
cp .env.example .env        # у Windows cmd: copy .env.example .env
# задати свої паролі у .env
docker compose up --build -d
```

Застосунок: http://localhost:8000/docs

Дані бази зберігаються у volume `db_data` і переживають `docker compose down`. Команда `docker compose down -v` видаляє й дані.

## Розгортання в AWS

Потрібні: AWS CLI (налаштований через `aws configure`), Terraform, Docker.

1. Створити інфраструктуру:

```bash
cd terraform
cp terraform.tfvars.example terraform.tfvars    # задати db_password
terraform init
terraform apply
```

2. Завантажити образ у реєстр (`REPO_URL` виводить `terraform output -raw ecr_repository_url`):

```bash
aws ecr get-login-password --region eu-north-1 | docker login --username AWS --password-stdin REPO_URL
docker build -t spotify-lab-api .
docker tag spotify-lab-api:latest REPO_URL:latest
docker push REPO_URL:latest
aws ecs update-service --cluster spotify-lab-cluster --service spotify-lab-service --force-new-deployment --region eu-north-1
```

3. Знайти публічну IP: консоль AWS → ECS → кластер `spotify-lab-cluster` → сервіс → Tasks → поле Public IP. Далі відкрити `http://IP:8000/docs`.

## Видалення ресурсів

```bash
cd terraform
terraform destroy
```

## Безпека

- Паролі й ключі не зберігаються в коді та репозиторії: `.env`, `terraform.tfvars`, `*.tfstate` та `.terraform/` перелічені в `.gitignore`.
- Контейнер працює від непривілейованого користувача, базовий образ має зафіксовану версію.
- База не має публічної адреси; назовні відкритий лише порт застосунку (8000).