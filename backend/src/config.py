import os

from sqlalchemy import URL


def database_url() -> URL:
    return URL.create(
        "postgresql+psycopg",
        host=os.getenv("POSTGRES_HOST", "127.0.0.1"),
        port=int(os.getenv("POSTGRES_PORT", "5432")),
        username=os.getenv("POSTGRES_USER", "it_and_dot"),
        password=os.getenv("POSTGRES_PASSWORD", "local-development-only"),
        database=os.getenv("POSTGRES_DB", "it_and_dot"),
    )
