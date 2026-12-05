from fastapi import FastAPI

from .api.analytics import router as analytics_router
from .api.comparisons import router as comparisons_router
from .api.documents import router as documents_router
from .api.health import router as health_router
from .api.projects import router as projects_router

app = FastAPI(
    title="Сборщик правок",
    docs_url="/api/docs",
    redoc_url="/api/redoc",
    openapi_url="/api/openapi.json",
    swagger_ui_oauth2_redirect_url="/api/docs/oauth2-redirect",
)
app.include_router(health_router, prefix="/api")
app.include_router(projects_router, prefix="/api")
app.include_router(documents_router, prefix="/api")
app.include_router(comparisons_router, prefix="/api")
app.include_router(analytics_router, prefix="/api")
