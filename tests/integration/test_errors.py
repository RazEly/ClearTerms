"""Integration tests: domain-exception to HTTP-response mapping."""


import httpx
import pytest

# --- error mapping ---
#
# Each test builds a throwaway probe app rather than registering routes on the
# shared app.main.app singleton — routes added to the real app are never
# removed and would leak into every later test in the session.


async def _probe_app_response(exc: Exception) -> httpx.Response:
    """Raise `exc` from a route on a throwaway app wired with the real handlers."""
    from app.api.errors import register_exception_handlers
    from fastapi import FastAPI

    probe = FastAPI()
    register_exception_handlers(probe)

    @probe.get("/boom")
    async def boom() -> None:
        raise exc

    transport = httpx.ASGITransport(app=probe)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        return await c.get("/boom")


@pytest.mark.parametrize(
    ("exception_type", "status_code", "detail", "retry_after"),
    [
        ("QueueFullError", 503, "Analysis queue is full, try again shortly", "30"),
        ("QueueShutdownError", 503, "Analysis is shutting down, try again shortly", "30"),
        ("QueueTimeoutError", 504, "Analysis is taking longer than expected, try again shortly", None),
    ],
)
async def test_queue_errors_map_to_the_public_http_contract(
    exception_type: str, status_code: int, detail: str, retry_after: str | None
) -> None:
    from app.services import exceptions

    exception = getattr(exceptions, exception_type)()
    resp = await _probe_app_response(exception)
    assert resp.status_code == status_code
    assert resp.json()["detail"] == detail
    if retry_after is not None:
        assert resp.headers["Retry-After"] == retry_after
    else:
        assert "Retry-After" not in resp.headers
