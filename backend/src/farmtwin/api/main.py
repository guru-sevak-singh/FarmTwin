"""FastAPI application. Run with: uv run uvicorn farmtwin.api.main:app --reload"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy import Engine

from farmtwin import __version__
from farmtwin.api import errors
from farmtwin.api.routes import history as history_routes
from farmtwin.api.routes import machines as machine_routes
from farmtwin.api.routes import points as point_routes
from farmtwin.config import Settings, get_settings
from farmtwin.db.engine import make_engine


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    """Settings are validated before the app is built, so production refuses to start
    without its required configuration (spec api-access)."""
    settings = settings or get_settings()
    owns_engine = engine is None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.engine is None:
            app.state.engine = make_engine(settings.sqlalchemy_url())
        yield
        if owns_engine and app.state.engine is not None:
            app.state.engine.dispose()

    app = FastAPI(title="FarmTwin", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    errors.install(app)
    app.include_router(machine_routes.router)
    app.include_router(point_routes.router)
    app.include_router(history_routes.router)

    @app.get("/health", tags=["meta"])
    def health() -> dict:
        """Public liveness check. Does not touch the database, so cold starts stay fast."""
        return {"status": "ok", "version": __version__}

    return app


def __getattr__(name: str):
    # `farmtwin.api.main:app` for Uvicorn, built on first access (not at import time,
    # so tests can import this module without any configuration).
    if name == "app":
        return create_app()
    raise AttributeError(name)
