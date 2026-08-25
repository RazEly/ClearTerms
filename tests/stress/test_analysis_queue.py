"""Stress tests for the bounded analysis worker queue.

These are intentionally separate from the small, deterministic unit checks:
they create a burst large enough to catch leaked pending counters, duplicated
work, or a concurrency limit that only works at low load.
"""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services.queue import AnalysisQueue

pytestmark = pytest.mark.stress


async def test_queue_drains_a_concurrent_burst_without_exceeding_worker_limit(
    file_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    workers = 4
    jobs = 80
    queue = AnalysisQueue()
    running = 0
    peak_running = 0
    completed: list[int] = []
    lock = asyncio.Lock()

    await queue.start(file_session_factory, workers=workers, maxsize=jobs, timeout=10)
    try:

        async def job(session: AsyncSession, job_id: int) -> int:
            nonlocal running, peak_running
            # Execute a real query so the burst covers worker session checkout,
            # not just asyncio scheduling.
            await session.execute(text("SELECT 1"))
            async with lock:
                running += 1
                peak_running = max(peak_running, running)
            await asyncio.sleep(0.01)
            async with lock:
                running -= 1
                completed.append(job_id)
            return job_id

        results = await asyncio.wait_for(
            asyncio.gather(
                *(
                    queue.submit(
                        user_id=job_id % 9,
                        job=lambda session, job_id=job_id: job(session, job_id),
                    )
                    for job_id in range(jobs)
                )
            ),
            timeout=10,
        )
    finally:
        await queue.stop()

    assert sorted(results) == list(range(jobs))
    assert sorted(completed) == list(range(jobs))
    assert peak_running == workers
    assert queue._pending == {}
