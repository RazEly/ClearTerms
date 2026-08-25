import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import JSONResponse

from app.api import api_router
from app.api.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.db.engine import SessionFactory
from app.services import readiness as readiness_service
from app.services.queue import queue
from app.services.rate_limit import sweep_loop


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    setup_logging()
    # Do not make process startup depend on external services: /health is a
    # liveness probe and must stay available while the database or model
    # provider recovers. /ready performs those dependency checks instead.
    await queue.start(SessionFactory)
    # Background purge of expired rate-limit rows; cancelled on shutdown.
    sweep_task = asyncio.create_task(sweep_loop())
    try:
        yield
    finally:
        sweep_task.cancel()
        # Await cancellation so shutdown never leaves a pending task attached
        # to a loop that is about to close.
        await asyncio.gather(sweep_task, return_exceptions=True)
        await queue.stop()


app = FastAPI(title="ClearTerms", lifespan=lifespan)
app.include_router(api_router)
register_exception_handlers(app)


@app.get("/")
def root() -> dict[str, str]:
    return {
        "service": "ClearTerms",
        "docs": "/docs",
        "health": "/health",
        "readiness": "/ready",
    }


@app.get("/health")
def health() -> dict[str, str]:
    """Liveness only: a running process answers even while dependencies recover."""
    return {"status": "ok"}


@app.get("/ready")
async def ready() -> JSONResponse:
    """Readiness: require database, storage and the configured LLM provider."""
    is_ready, checks = await readiness_service.check()
    return JSONResponse(
        status_code=200 if is_ready else 503,
        content={"status": "ready" if is_ready else "not_ready", "checks": checks},
    )
