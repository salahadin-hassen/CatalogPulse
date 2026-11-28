"""FastAPI application factory.

    uvicorn catalogpulse.api.app:app --port 8100     # or: catalogpulse serve
"""

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, OperationalError

from catalogpulse import __version__
from catalogpulse.api.routes import data, exports, sources_runs
from catalogpulse.api.run_manager import RunManager
from catalogpulse.config import Settings, get_settings
from catalogpulse.db import make_engine, make_session_factory
from catalogpulse.logging import configure_logging, get_logger

log = get_logger("api")
WEB_DIST = Path(__file__).resolve().parents[3] / "web" / "dist"


def create_app(settings: Settings | None = None, *, run_manager: RunManager | None = None,
               serve_frontend: bool = True) -> FastAPI:
    settings = settings or get_settings()
    engine = run_manager.engine if run_manager else make_engine(settings.database_url)
    factory = run_manager.factory if run_manager else make_session_factory(engine)
    manager = run_manager or RunManager(engine, factory, settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            reaped = manager.reap_stale_runs()
            if reaped:
                log.warning("marked interrupted runs as failed", extra={"ctx": {"runs": reaped}})
        except OperationalError:
            log.error("database unavailable at startup; API will return 503 until it is up")
        yield

    app = FastAPI(title="CatalogPulse API", version=__version__, lifespan=lifespan,
                  description="Allowlisted catalogue extraction, monitoring and export.")
    app.state.session_factory = factory
    app.state.run_manager = manager
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                       allow_methods=["GET", "POST"], allow_headers=["Content-Type"],
                       expose_headers=["Content-Disposition", "X-Record-Count"])

    @app.exception_handler(DBAPIError)
    async def db_error(_request: Request, exc: DBAPIError):
        log.error("database error", extra={"ctx": {"error": type(exc.orig).__name__}})
        status = 503 if isinstance(exc, OperationalError) else 500
        msg = "database unavailable" if status == 503 else "database error"
        return JSONResponse({"detail": msg}, status_code=status)

    @app.get("/api/health", tags=["meta"])
    def health():
        with factory() as s:
            s.execute(text("select 1"))
        return {"status": "ok", "version": __version__}

    app.include_router(data.router)
    app.include_router(sources_runs.router)
    app.include_router(exports.router)

    if serve_frontend and (WEB_DIST / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse({"detail": "not found"}, status_code=404)
            candidate = (WEB_DIST / path).resolve()
            if path and candidate.is_file() and WEB_DIST in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(WEB_DIST / "index.html")

    return app


def _default_app() -> FastAPI:
    s = get_settings()
    configure_logging(s.log_level, s.log_json)
    return create_app(s)


def __getattr__(name: str):  # lazy so importing the module doesn't connect anywhere
    if name == "app":
        return _default_app()
    raise AttributeError(name)
