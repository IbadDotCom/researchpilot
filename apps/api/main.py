from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from apps.api.config import get_settings
from apps.api.db.session import init_db
from apps.api.routers.ask import router as ask_router
from apps.api.routers.compare import router as compare_router
from apps.api.routers.evals import router as evals_router
from apps.api.routers.health import router as health_router
from apps.api.routers.metrics import router as metrics_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    settings.ensure_directories()
    await init_db()
    yield
    # Shutdown
    from apps.api.observability.tracing import shutdown
    shutdown()

def create_app() -> FastAPI:
    app = FastAPI(
        title="ResearchPilot",
        description="Agentic RAG research copilot over arXiv papers",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(health_router, tags=["health"])
    app.include_router(ask_router, tags=["ask"])
    app.include_router(evals_router, tags=["evals"])
    app.include_router(compare_router, tags=["compare"])
    app.include_router(metrics_router, tags=["observability"])

    return app


app = create_app()