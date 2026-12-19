"""FastAPI application. Run with: uv run uvicorn farmtwin.api.main:app --reload"""

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine

from farmtwin import __version__
from farmtwin.api import errors, live
from farmtwin.api.deps import check_admin_token
from farmtwin.api.routes import device as device_routes
from farmtwin.api.routes import farm as farm_routes
from farmtwin.api.routes import history as history_routes
from farmtwin.api.routes import locate as locate_routes
from farmtwin.api.routes import machines as machine_routes
from farmtwin.api.routes import plans as plan_routes
from farmtwin.api.routes import points as point_routes
from farmtwin.api.routes import sections as section_routes
from farmtwin.api.routes import units as unit_routes
from farmtwin.api.routes import walks as walk_routes
from farmtwin.config import Settings, get_settings
from farmtwin.db.engine import make_engine


def create_app(
    settings: Settings | None = None,
    engine: Engine | None = None,
    listen_for_notifications: bool = True,
    live_auth_timeout_s: float = 5.0,
    live_ping_interval_s: float = 30.0,
) -> FastAPI:
    """Settings are validated before the app is built, so production refuses to start
    without its required configuration (spec api-access)."""
    settings = settings or get_settings()
    owns_engine = engine is None

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if app.state.engine is None:
            app.state.engine = make_engine(settings.sqlalchemy_url())
        app.state.live.loop = asyncio.get_running_loop()
        listener = None
        if listen_for_notifications:
            url = app.state.engine.url.set(drivername="postgresql")
            listener = live.NotifyListener(
                url.render_as_string(hide_password=False), app.state.live
            )
            listener.start()
        app.state.notify_listener = listener
        yield
        if listener is not None:
            listener.stop()
        if owns_engine and app.state.engine is not None:
            app.state.engine.dispose()

    app = FastAPI(title="FarmTwin", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.engine = engine
    app.state.live = live.LiveHub(
        check_token=lambda token: check_admin_token(token, settings),
        auth_timeout_s=live_auth_timeout_s,
        ping_interval_s=live_ping_interval_s,
    )
    errors.install(app)
    if settings.dashboard_origins:  # the web dashboard; the admin token is still required
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.dashboard_origins,
            allow_methods=["GET"],
            allow_headers=["Authorization"],
            expose_headers=["Date"],  # lets the dashboard correct a wrong computer clock
        )
    app.include_router(machine_routes.router)
    app.include_router(device_routes.router)
    app.include_router(point_routes.router)
    app.include_router(walk_routes.router)
    app.include_router(unit_routes.router)
    app.include_router(farm_routes.router)
    app.include_router(plan_routes.router)
    app.include_router(section_routes.router)
    app.include_router(locate_routes.router)
    app.include_router(history_routes.router)
    app.include_router(live.router)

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
