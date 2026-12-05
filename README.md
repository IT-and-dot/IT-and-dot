# Сборщик правок

Приложение для сравнения документов и проверки расхождений. Проекты хранятся в PostgreSQL.

## Запуск через Docker Compose

Из корня репозитория запустите приложение через Compose.

```sh
docker compose -f infra/compose.yaml up --build
```

На `http://127.0.0.1:8080` можно создать и выбрать проект. Compose запускает PostgreSQL с постоянным томом, а бэкенд применяет миграции Alembic перед запуском. Проверка API доступна по пути `/api/health`, документация — `/api/docs`.

Для изменения адреса, порта или настроек базы скопируйте `infra/.env.example` в `infra/.env`. Запустите Compose командой `docker compose --env-file infra/.env -f infra/compose.yaml up --build`. Для сервера задайте свой `POSTGRES_PASSWORD` при первом запуске базы.

## Разработка без Docker

Для API нужны Python 3.11, зависимости из `backend/requirements.txt` и запущенный PostgreSQL. Переменные `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD` и `POSTGRES_DB` настраивают подключение. По умолчанию API ищет базу на `127.0.0.1:5432`.

```sh
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m alembic upgrade head
python -m uvicorn src.main:app --reload
```

Для React нужен Node.js 24. Запустите фронтенд в другом терминале из корня репозитория.

```sh
cd frontend
npm ci
npm run dev
```

Vite открывает сайт на `http://localhost:5173` и пересылает запросы `/api` в FastAPI на порту 8000. Команда `npm run build` проверяет типы и собирает фронтенд.
