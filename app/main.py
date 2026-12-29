from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncGenerator

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.routes import router as api_router
from app.brokers.registry import BrokerRegistry
from app.config import Settings, get_settings
from app.database.store import DatabaseStore
from app.execution.engine import ExecutionEngine


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
        registry = BrokerRegistry(cfg)
        store = DatabaseStore(cfg.resolved_db_path)
        execution = ExecutionEngine(registry=registry, store=store)

        app.state.settings = cfg
        app.state.registry = registry
        app.state.store = store
        app.state.execution = execution

        await registry.startup(store=store)
        try:
            yield
        finally:
            registry.persist_state(store)
            await execution.stop()
            await registry.shutdown()

    app = FastAPI(
        title=cfg.app_name,
        version="1.0.0",
        description="Multi-Broker Trading Bot supporting Binance, Exness, Capital.com, and Paper Trading.",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
