<div align="center">

![Логотип НУ «Львівська політехніка»](docs/logo.png)

МІНІСТЕРСТВО ОСВІТИ І НАУКИ УКРАЇНИ  
НАЦІОНАЛЬНИЙ УНІВЕРСИТЕТ «ЛЬВІВСЬКА ПОЛІТЕХНІКА»  
Кафедра комп’ютерних систем та автоматики

**ЗВІТ**  
про виконання лабораторної роботи № 1  
з дисципліни «Хмарні системи»  
на тему «Розгортання застосунку на хмарному провайдері»

Виконав: студент групи Ір-34  
Лемчик Орест Юрійович  

Львів — 2026

</div>

<div style="page-break-after: always;"></div>

## Мета

Запакувати власний REST API у Docker-контейнер, описати інфраструктуру як код (Terraform) і розгорнути застосунок у хмарі AWS із керованою базою даних. Виконано завдання 1 і 2.

Репозиторій: ____ (посилання на GitHub)  
Публічна адреса застосунку: http://16.171.36.56:8000/docs (тимчасова)

## Завдання 1. Застосунок у контейнері

Застосунок — REST API на Python (FastAPI) для музичного сервісу з базою MySQL 8 (артисти, альбоми, пісні, плейлисти). Схема бази відтворена за ER-діаграмою з курсу «Бази даних і знань» (файл db/init.sql).

Основні рядки Dockerfile:

FROM python:3.12.8-slim-bookworm  
WORKDIR /app  
COPY requirements.txt .  
RUN pip install --no-cache-dir -r requirements.txt  
RUN useradd --system --no-create-home appuser  
COPY app/ ./app/  
COPY db/ ./db/  
USER appuser  
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

Вимоги завдання:

- версія базового образу зафіксована (не latest);
- залежності встановлюються окремим шаром до копіювання коду;
- процес працює не від root (користувач appuser);
- compose.yaml піднімає застосунок разом із MySQL однією командою docker compose up --build -d, дані бази зберігаються у volume db_data і переживають docker compose down.

![docker compose ps](docs/screenshots/02-compose-ps.png)

## Завдання 2. Розгортання в хмарі через Terraform

Інфраструктура в AWS (регіон eu-north-1) описана в каталозі terraform/ і створюється командою terraform apply:

- ECR — приватний реєстр образів;
- RDS MySQL — керована база даних без публічної адреси;
- ECS Fargate — запуск контейнера з публічною IP;
- security group бази дозволяє порт 3306 лише від security group застосунку;
- IAM-роль задачі та CloudWatch Logs для логів.

Рядок підключення до бази передається застосунку через змінні середовища, пароль задається у terraform.tfvars, який додано до .gitignore і не потрапляє в репозиторій. Образ завантажується в ECR, після чого сервіс ECS оновлюється. Команда terraform destroy видаляє всі ресурси.

![terraform apply](docs/screenshots/07-terraform-apply.png)

![ECS: задача Running](docs/screenshots/10-ecs-task.png)

![RDS: база Available](docs/screenshots/09-rds.png)

Застосунок доступний за публічною адресою й записує дані в керовану базу (запис артиста створено через POST /artists і повернено через GET /artists).

![Swagger на публічній адресі](docs/screenshots/13-swagger-aws.png)

## Висновки

Під час роботи застосунок було запаковано в Docker-образ, локально піднято разом із MySQL через Docker Compose, а потім за допомогою Terraform розгорнуто в AWS: образ у ECR, керована база в RDS, контейнер на ECS Fargate. Інфраструктура відтворюється з порожнього акаунта командою terraform apply та повністю прибирається командою terraform destroy.