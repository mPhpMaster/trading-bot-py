from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.ai.advisor import AIAdvisor
from app.api.routes import router as api_router
from app.brokers.registry import BrokerRegistry
from app.config import Settings, get_settings
from app.database.store import DatabaseStore
from app.execution.engine import ExecutionEngine
from app.notifications.notifier import AlertNotifier


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        registry = BrokerRegistry(cfg)
        store = DatabaseStore(cfg.resolved_db_path)
        notifier = AlertNotifier(store=store)
        ai_advisor = AIAdvisor(store=store, settings=cfg)
        execution = ExecutionEngine(
            registry=registry,
            store=store,
            notifier=notifier,
            ai_advisor=ai_advisor,
        )

        app.state.settings = cfg
        app.state.registry = registry
        app.state.store = store
        app.state.notifier = notifier
        app.state.ai_advisor = ai_advisor
        app.state.execution = execution

        await registry.startup(store=store)
        execution.start_background_monitor()
        try:
            yield
        finally:
            await execution.stop_background_monitor()
            await execution.stop()
            registry.persist_state(store)
            await registry.shutdown()

    app = FastAPI(
        title=cfg.app_name,
        version="1.0.0",
        description="Multi-Broker Trading Bot supporting Binance, Exness, Capital.com, and Paper Trading.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def optional_api_token_guard(request: Request, call_next: Any) -> Any:
        token = cfg.api_auth_token.strip()
        if token and request.url.path.startswith("/api/") and request.method in {"POST", "PUT", "DELETE"}:
            auth_header = request.headers.get("Authorization", "")
            api_key = request.headers.get("X-API-Key", "")
            bearer = auth_header[7:].strip() if auth_header.startswith("Bearer ") else ""
            if bearer != token and api_key != token:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "API authentication token required.", "code": "UNAUTHORIZED"},
                )
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        errors = exc.errors()
        first = errors[0] if errors else {}
        field = ".".join(str(p) for p in first.get("loc", []) if p != "body")
        msg = first.get("msg", "Invalid input values.")
        detail = f"Invalid value for '{field}': {msg}" if field else msg
        return JSONResponse(status_code=422, content={"detail": detail, "code": "VALIDATION_ERROR"})

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        clean_msg = str(exc.args[0]) if exc.args else str(exc)
        return JSONResponse(
            status_code=500,
            content={
                "detail": clean_msg or "An unexpected server error occurred. Please try again.",
                "code": "INTERNAL_ERROR",
            },
        )

    app.include_router(api_router)
    return app


app = create_app()
