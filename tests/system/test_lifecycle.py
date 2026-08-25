"""System checks for application process lifecycle wiring."""

import asyncio

import pytest

from app import main

pytestmark = pytest.mark.system


async def test_lifespan_starts_workers_without_waiting_for_dependencies(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A dependency outage must affect readiness, never process liveness/startup."""
    events: list[str] = []

    async def start_worker_pool(*args: object, **kwargs: object) -> None:
        events.append("queue-start")

    async def stop_worker_pool() -> None:
        events.append("queue-stop")

    async def idle_sweeper() -> None:
        # The real sweep loop sleeps before touching the database. This test
        # substitutes an equally idle task so startup cannot accidentally make
        # readiness a prerequisite for liveness.
        await asyncio.Event().wait()

    monkeypatch.setattr(main.queue, "start", start_worker_pool)
    monkeypatch.setattr(main.queue, "stop", stop_worker_pool)
    monkeypatch.setattr(main, "sweep_loop", idle_sweeper)

    async with main.lifespan(main.app):
        # No readiness probe is called during startup, so a recovering database,
        # storage service, or model provider cannot keep /health from serving.
        assert main.health() == {"status": "ok"}
        assert events == ["queue-start"]

    assert events == ["queue-start", "queue-stop"]
