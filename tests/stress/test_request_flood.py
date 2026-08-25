"""Opt-in high-volume request flood for the liveness endpoint.

The default is a CI-friendly burst. Set ``CLEARTERMS_STRESS_REQUESTS=1000000``
to exercise one million in-process HTTP requests before a deployment test.
This verifies application dispatch, not proxy/network capacity.
"""

import asyncio
import os

import httpx
import pytest

from app.main import app

pytestmark = pytest.mark.stress


async def test_health_endpoint_handles_configured_request_flood() -> None:
    requests = int(os.environ.get("CLEARTERMS_STRESS_REQUESTS", "2000"))
    concurrency = int(os.environ.get("CLEARTERMS_STRESS_CONCURRENCY", "100"))
    assert requests > 0
    assert concurrency > 0

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        for offset in range(0, requests, concurrency):
            batch = min(concurrency, requests - offset)
            responses = await asyncio.gather(*(client.get("/health") for _ in range(batch)))
            assert all(response.status_code == 200 for response in responses)
            assert all(response.json() == {"status": "ok"} for response in responses)
