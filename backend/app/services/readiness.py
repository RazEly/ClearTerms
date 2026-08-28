"""Dependency-aware readiness checks for the service process.

Liveness is intentionally separate: a running process must not be restarted
because a dependency has a transient outage. Readiness says whether this
instance can currently serve its core product operations.
"""

import asyncio
import json
import logging
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Awaitable, Callable

from sqlalchemy import text

from app.core import storage
from app.core.config import settings
from app.db.engine import engine

logger = logging.getLogger(__name__)

# OpenRouter's single-model API uses the singular ``/model/{author}/{slug}``
# route. ``/models`` lists all models; appending a slug to it returns 404.
_OPENROUTER_MODEL_URL = "https://openrouter.ai/api/v1/model/"


async def _database() -> None:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))


async def _storage() -> None:
    await storage.check_ready(settings.readiness_timeout_seconds)


def _ollama_probe(model_name: str) -> None:
    """Require both a reachable Ollama daemon and the given model."""
    url = f"{settings.ollama_base_url.rstrip('/')}/api/tags"
    with urllib.request.urlopen(url, timeout=settings.readiness_timeout_seconds) as response:
        payload = response.read().decode("utf-8")
    models = json.loads(payload).get("models", [])
    if not any(model.get("name") == model_name for model in models):
        raise RuntimeError(f"configured model {model_name!r} is unavailable")


def _openrouter_probe() -> None:
    """Check that OpenRouter currently publishes the configured model.

    Model metadata is public, so this avoids consuming an inference request or
    sending a credential merely to establish that the configured slug resolves.
    Keep the provider/model separator (and optional ``:variant`` suffix) in
    the path: OpenRouter routes this endpoint as ``/model/{author}/{slug}``.
    """
    slug = urllib.parse.quote(settings.agent_model, safe="/:")
    request = urllib.request.Request(f"{_OPENROUTER_MODEL_URL}{slug}")
    with urllib.request.urlopen(request, timeout=settings.readiness_timeout_seconds):
        pass


async def _model_provider() -> None:
    if not settings.use_openrouter:
        await asyncio.to_thread(_ollama_probe, settings.agent_model)
        return
    try:
        await asyncio.to_thread(_openrouter_probe)
    except (TimeoutError, OSError, ValueError, urllib.error.URLError):
        # An OpenRouter outage need not make the service unavailable while the
        # configured local failover model can still handle analyses.
        logger.warning("OpenRouter readiness probe failed; checking Ollama fallback")
        await asyncio.to_thread(_ollama_probe, settings.ollama_fallback_model)


async def _check(
    name: str, check: Callable[[], Awaitable[None]]
) -> tuple[str, str]:
    """Run one dependency check with a caller-visible timeout and opaque failure."""
    try:
        await asyncio.wait_for(check(), timeout=settings.readiness_timeout_seconds)
    except (
        TimeoutError,
        OSError,
        RuntimeError,
        ValueError,
        urllib.error.URLError,
    ):
        # Dependency outages are the normal reason this endpoint exists; avoid
        # turning every probe during an outage into an exception traceback.
        logger.warning("readiness check unavailable: %s", name)
        return name, "unavailable"
    except Exception:
        logger.exception("unexpected readiness check failure: %s", name)
        return name, "unavailable"
    return name, "ok"


async def check() -> tuple[bool, dict[str, str]]:
    """Return dependency statuses and whether this instance is ready for traffic."""
    results = await asyncio.gather(
        _check("database", _database),
        _check("storage", _storage),
        _check("model_provider", _model_provider),
    )
    checks = dict(results)
    return all(status == "ok" for status in checks.values()), checks
