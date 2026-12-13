from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app import __version__
from app.core.config import get_settings
from app.core.db import get_engine, get_session_factory, init_db
from app.core.errors import AppError
from app.core.logging import get_logger, request_id_ctx, setup_logging
from app.core.admin_router import router as admin_router
from app.core.cron import router as cron_router
from app.core.events_router import router as events_router
from app.core.leads_router import router as leads_router
from app.core.middleware import BodySizeLimitMiddleware, RequestIdMiddleware, SecurityHeadersMiddleware
from app.demo.router import router as demo_router
from app.invoices.router import router as invoices_router
from app.invoices.service import recover_stuck_jobs
from app.tenants.router import router as tenants_router

STATIC_DIR = Path(__file__).parent / "static"
logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    settings = get_settings()
    if settings.storage_backend == "local":
        settings.storage_path()
    init_db()
    session = get_session_factory()()
    try:
        recovered = recover_stuck_jobs(session)
        if recovered:
            logger.info("Recovered stuck jobs", extra={"action": "recover", "latency_ms": recovered})
    finally:
        session.close()
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="InvoiceGuard",
        description="AI accounts-payable agent — extract, validate, approve, export.",
        version=__version__,
        lifespan=lifespan,
    )

    max_body = settings.max_upload_bytes * settings.max_files_per_request + 1_000_000
    app.add_middleware(BodySizeLimitMiddleware, max_bytes=max_body)
    app.add_middleware(SecurityHeadersMiddleware)
    app.add_middleware(RequestIdMiddleware)

    @app.exception_handler(AppError)
    async def app_error_handler(request: Request, exc: AppError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or request_id_ctx.get()
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict(request_id))

    @app.exception_handler(RequestValidationError)
    async def validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
        request_id = getattr(request.state, "request_id", None) or request_id_ctx.get()
        # Never echo raw input values (Pydantic includes "input" / "ctx" by default).
        details = []
        for err in exc.errors():
            details.append(
                {
                    "loc": list(err.get("loc", [])),
                    "msg": err.get("msg", "Invalid value"),
                    "type": err.get("type", "value_error"),
                }
            )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request",
                    "details": details,
                    "request_id": request_id,
                }
            },
        )

    app.include_router(tenants_router)
    app.include_router(invoices_router)
    app.include_router(demo_router)
    app.include_router(leads_router)
    app.include_router(events_router)
    app.include_router(admin_router)
    app.include_router(cron_router)

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    def index() -> FileResponse:
        return FileResponse(STATIC_DIR / "index.html")

    @app.get("/health")
    def health() -> dict:
        db_ok = False
        try:
            with get_engine().connect() as conn:
                conn.execute(text("SELECT 1"))
            db_ok = True
        except Exception:  # noqa: BLE001
            db_ok = False
        return {
            "status": "ok" if db_ok else "degraded",
            "version": __version__,
            "db": db_ok,
            "llm_provider": settings.llm_provider,
            "llm_fallback_provider": settings.llm_fallback_provider,
            "storage_backend": settings.storage_backend,
            "demo_mode": settings.demo_mode,
        }

    return app


app = create_app()
