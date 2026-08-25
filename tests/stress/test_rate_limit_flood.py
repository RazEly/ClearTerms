"""Concurrent abuse flood against the database-backed fixed-window limiter."""

import asyncio

import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.services import rate_limit
from app.services.exceptions import RateLimitError

pytestmark = pytest.mark.stress


async def test_concurrent_request_flood_allows_only_the_configured_budget(
    file_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    """The atomic upsert must hold under a burst, not merely sequential calls."""
    attempts = 200
    limit = 7

    async def request() -> bool:
        try:
            await rate_limit.enforce(
                "stress-flood",
                "one-client",
                limit,
                3600,
                session_factory=file_session_factory,
            )
        except RateLimitError:
            return False
        return True

    accepted = await asyncio.gather(*(request() for _ in range(attempts)))
    assert sum(accepted) == limit
    assert len(accepted) - sum(accepted) == attempts - limit
