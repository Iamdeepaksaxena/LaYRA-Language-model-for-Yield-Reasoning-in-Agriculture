"""Application factory.

Run from the repository root:

    uvicorn app.backend.main:app --reload
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .api import router
from .config import Settings
from .engine import Engine, build_engine
from .middleware import RateLimitMiddleware, RequestContextMiddleware
from .registry import ModelNotAvailable, UnknownModel


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    """Build the app. ``settings`` and ``engine`` are injectable so tests need no weights."""
    settings = settings or Settings.from_env()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    app = FastAPI(
        title="LaYRA API",
        version="1.0.0",
        description="Inference API for LaYRA, a TinyLlama-1.1B agriculture LLM trained with DAPT, SFT and DPO.",
    )
    app.state.settings = settings
    app.state.engine = engine or build_engine(settings)
    logging.getLogger("layra").info("engine=%s device=%s", app.state.engine.name, app.state.engine.device)

    # Added last = outermost, so the request id/logging also covers rate-limited responses.
    app.add_middleware(RateLimitMiddleware, limit_per_minute=settings.rate_limit_per_minute)
    app.add_middleware(RequestContextMiddleware)

    @app.exception_handler(UnknownModel)
    async def _unknown_model(_: Request, exc: UnknownModel) -> JSONResponse:
        return JSONResponse({"detail": f"Unknown model '{exc.args[0]}'. Use one of: dapt, sft, dpo."},
                            status_code=404)

    @app.exception_handler(ModelNotAvailable)
    async def _unavailable(_: Request, exc: ModelNotAvailable) -> JSONResponse:
        return JSONResponse({"detail": str(exc)}, status_code=503)

    app.include_router(router)
    if settings.frontend_dir.is_dir():  # mounted last so /api/* keeps priority
        app.mount("/", StaticFiles(directory=settings.frontend_dir, html=True), name="frontend")
    return app



def __getattr__(name: str):
    """Lazy module-level ``app`` so ``uvicorn app.backend.main:app`` works but importing
    ``create_app`` (tests) does not load models or fail when weights are absent."""
    if name == "app":
        global _app
        if _app is None:
            _app = create_app()
        return _app
    raise AttributeError(name)


_app: FastAPI | None = None
