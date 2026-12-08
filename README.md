# Spotify-like REST API в AWS

Лабораторні роботи з хмарних систем:

- **Лаб. 1** (завдання 1–2): REST API у Docker-контейнері, розгорнутий в AWS за допомогою Terraform.
- **Лаб. 2** (завдання 1–2): автоматичне масштабування та сценарій навантажувального тестування.

## Опис

REST API на **Python (FastAPI)** для музичного сервісу з базою **MySQL 8**. Схема бази відтворює спрощений Spotify (`db/init.sql`). Таблиці створюються автоматично під час старту застосунку, якщо їх ще немає.

## Публічна адреса

Після `terraform apply` адресу дає `terraform -chdir=terraform output -raw app_url` (вигляд `http://spotify-lab-alb-XXXX.eu-north-1.elb.amazonaws.com`). Swagger UI: `<адреса>/docs`. Адреса стала, на відміну від лаби 1, де це була змінна IP задачі. Після `terraform destroy` сервіс недоступний.

![Swagger UI (лаба 1)](docs/screenshots/13-swagger-aws.png)

## Ендпоінти

| Метод | Шлях | Опис |
|-------|------|------|
| GET | `/health` | Перевірка стану сервісу (не звертається до бази) |
| GET | `/artists?limit=&offset=` | Список артистів (пагінація, `limit` 1–100, за замовч. 50) |
| GET | `/artists/{id}` | Артист за ідентифікатором |
| POST | `/artists` | Створити артиста |
| GET | `/albums?limit=&offset=` | Список альбомів (пагінація) |
| POST | `/albums` | Створити альбом |
| GET | `/songs?limit=&offset=` | Список пісень, найновіші першими (пагінація) |
| GET | `/songs/{id}` | Пісня за ідентифікатором з іменами артистів |
| POST | `/songs` | Створити пісню (опційно з `album_id` та `artist_ids`) |

Зміни відносно лаби 1: списки з пагінацією, додано читання за `id`, застосунок використовує пул з'єднань з БД.

## Архітектура (AWS, регіон eu-north-1)

| Ресурс | Призначення |
|--------|-------------|
| ECR | Приватний реєстр Docker-образу |
| RDS MySQL (`db.t3.micro`) | Керована база без публічної адреси |
| **Application Load Balancer** | Єдина публічна точка входу (порт 80), розподіляє запити між екземплярами, перевіряє `/health` |
| ECS Fargate | Екземпляри контейнера (0.25 vCPU / 512 МБ) |
| **Application Auto Scaling** | Від 1 до 4 екземплярів за середнім CPU (ціль 60 %) |
| Security groups | Інтернет → ALB (80); ALB → застосунок (8000); застосунок → база (3306) |
| IAM-роль задачі | Завантаження образу з ECR і запис логів |
| CloudWatch Logs | Логи застосунку (`/ecs/spotify-lab`) |

Деталі масштабування — `docs/AUTOSCALING.md`, навантажувальні тести — `docs/LOADTEST.md`.

## Структура проєкту

```
.
├── app/main.py                  FastAPI-застосунок (пул з'єднань, пагінація, GET за id)
├── db/init.sql                  Схема бази даних
├── loadtest/
│   ├── script.js                Сценарій k6 (1 запис + 9 читань, 3 фази)
│   └── results/                 Сюди k6 пише підсумок (summary.md / summary.json)
├── terraform/
│   ├── versions.tf              Провайдер AWS
│   ├── variables.tf             Змінні (регіон, база, пароль, параметри масштабування)
│   ├── main.tf                  ECR, RDS, security groups, ALB, ECS Fargate, автоскейлінг
│   ├── outputs.tf               Адреси реєстру, бази, ALB; назви кластера і сервісу
│   └── terraform.tfvars.example Приклад змінних
├── docs/
│   ├── AUTOSCALING.md           Параметри політики, cooldown, журнал прогону
│   ├── LOADTEST.md              Опис сценарію, запуск, результати
│   └── screenshots/             Скріншоти до звіту
├── Dockerfile
├── compose.yaml                 Локальний запуск: застосунок + MySQL
├── requirements.txt
├── .env.example
└── README.md
```

## Локальний запуск

Потрібен Docker.

```bash
cp .env.example .env        # у Windows cmd: copy .env.example .env
# задати свої паролі у .env
docker compose up --build -d
```

Застосунок: http://localhost:8000/docs. Дані зберігаються у volume `db_data`; `docker compose down -v` видаляє й дані.

Швидка перевірка сценарію навантаження локально: `k6 run -e PROFILE=smoke loadtest/script.js`.

## Розгортання в AWS

Потрібні: AWS CLI (`aws configure`), Terraform, Docker.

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

3. Дочекатися, поки ціль у target group стане `healthy` (1–3 хв), і відкрити `app_url` + `/docs`.

## Навантажувальний тест

```bash
k6 run -e BASE_URL=$(terraform -chdir=terraform output -raw app_url) loadtest/script.js
```

Докладніше й параметри — `docs/LOADTEST.md`.

## Видалення ресурсів

```bash
cd terraform
terraform destroy
```

ALB і додаткові екземпляри платні, тому ресурси слід видаляти одразу після тестів і захисту.

## Безпека

- Паролі й ключі не зберігаються в коді та репозиторії: `.env`, `terraform.tfvars`, `*.tfstate` та `.terraform/` у `.gitignore`.
- Контейнер працює від непривілейованого користувача, базовий образ має зафіксовану версію.
- База не має публічної адреси. Назовні відкритий лише порт 80 балансувальника; порт застосунку (8000) доступний тільки з security group ALB.
