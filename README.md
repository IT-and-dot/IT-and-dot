# Сборщик правок

Приложение для сравнения документов и проверки расхождений. Проекты, реестр и задания хранятся в PostgreSQL, оригиналы — в S3.

## Запуск через Docker Compose

Из корня репозитория запустите приложение через Compose.

```sh
docker compose -f infra/compose.yaml up --build
```

На `http://127.0.0.1:8080` можно создать проект, загрузить PDF, DOCX или TXT и скачать оригинал. Лимит загрузки — 25 МиБ на файл. Compose запускает PostgreSQL и S3-совместимый SeaweedFS с постоянными томами, создаёт бакет и применяет миграции Alembic. Проверка API доступна по пути `/api/health`, документация — `/api/docs`.

Для изменения настроек скопируйте `infra/.env.example` в `infra/.env`. Запустите Compose командой `docker compose --env-file infra/.env -f infra/compose.yaml up --build`. Для сервера задайте свои `POSTGRES_PASSWORD`, `S3_ACCESS_KEY` и `S3_SECRET_KEY` при первом запуске.

## Разработка без Docker

Для API нужны Python 3.11, зависимости из `backend/requirements.txt` и запущенный PostgreSQL. Переменные `POSTGRES_HOST`, `POSTGRES_PORT`, `POSTGRES_USER`, `POSTGRES_PASSWORD` и `POSTGRES_DB` настраивают подключение. По умолчанию API ищет базу на `127.0.0.1:5432`.

Для загрузки и скачивания нужны доступный S3 и созданный бакет. Для локального S3 укажите `S3_ENDPOINT_URL`, `S3_BUCKET`, `S3_ACCESS_KEY` и `S3_SECRET_KEY`. Регион по умолчанию — `us-east-1`, его можно изменить через `S3_REGION`.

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
