# Сборщик правок

Приложение для сравнения документов и проверки расхождений. Каркас включает React, FastAPI и Nginx.

## Запуск через Docker Compose

Из корня репозитория запустите приложение через Compose.

```sh
docker compose -f infra/compose.yaml up --build
```

Сайт открывается на `http://127.0.0.1:8080`. Он проверяет ответ `GET /api/health`. Документация API доступна по пути `/api/docs`.

Для изменения адреса или порта скопируйте `infra/.env.example` в `infra/.env`. Запустите Compose командой `docker compose --env-file infra/.env -f infra/compose.yaml up --build`.

## Разработка без Docker

Для API нужны Python 3.11 и зависимости из `backend/requirements.txt`.

```sh
cd backend
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn src.main:app --reload
```

Для React нужен Node.js 24. Запустите фронтенд в другом терминале из корня репозитория.

```sh
cd frontend
npm ci
npm run dev
```

Vite открывает сайт на `http://localhost:5173` и пересылает запросы `/api` в FastAPI на порту 8000. Команда `npm run build` проверяет типы и собирает фронтенд.
