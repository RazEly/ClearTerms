"""Concurrent HTTP behavior: many users and rapid, repeated actions."""

import asyncio
import random
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import settings
from app.db import engine as engine_module
from app.main import app
from tests.conftest import signup_headers

pytestmark = pytest.mark.stress


@asynccontextmanager
async def _concurrent_client(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    """Route each request to its own real database session/connection."""
    monkeypatch.setattr(engine_module, "SessionFactory", session_factory)
    app.dependency_overrides.clear()
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        yield client
    app.dependency_overrides.clear()


async def test_many_authenticated_users_can_act_on_one_post_concurrently(
    file_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Concurrent request sessions preserve one vote per user and no 500s."""
    users = 24
    monkeypatch.setattr(settings, "rate_limit_signup_max", users + 1)

    async with _concurrent_client(file_session_factory, monkeypatch) as client:
        author = await signup_headers(client, "load-author@example.com")
        created = await client.post(
            "/forum/posts",
            json={"title": "load target", "body": "one shared post"},
            headers=author,
        )
        assert created.status_code == 201, created.text
        post_id = created.json()["id"]
        headers = [
            await signup_headers(client, f"load-user-{index}@example.com")
            for index in range(users)
        ]

        responses = await asyncio.gather(
            *(
                client.put(
                    f"/forum/posts/{post_id}/vote",
                    json={"value": 1 if index % 2 else -1},
                    headers=user_headers,
                )
                for index, user_headers in enumerate(headers)
            )
        )
        assert all(response.status_code == 200 for response in responses), [
            (response.status_code, response.text) for response in responses
        ]

        detail = await client.get(f"/forum/posts/{post_id}", headers=author)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["like_count"] == users // 2
        assert body["dislike_count"] == users // 2


async def test_rapid_repeated_vote_clicks_are_atomic(
    file_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """One user pressing vote quickly never produces an integrity-error 500."""
    clicks = 80
    monkeypatch.setattr(settings, "rate_limit_vote_max", clicks + 1)

    async with _concurrent_client(file_session_factory, monkeypatch) as client:
        author = await signup_headers(client, "click-author@example.com")
        voter = await signup_headers(client, "click-voter@example.com")
        created = await client.post(
            "/forum/posts",
            json={"title": "click target", "body": "rapid voting target"},
            headers=author,
        )
        assert created.status_code == 201, created.text
        post_id = created.json()["id"]

        responses = await asyncio.gather(
            *(
                client.put(
                    f"/forum/posts/{post_id}/vote",
                    json={"value": 1 if index % 2 else -1},
                    headers=voter,
                )
                for index in range(clicks)
            )
        )
        assert all(response.status_code == 200 for response in responses), [
            (response.status_code, response.text) for response in responses
        ]

        detail = await client.get(f"/forum/posts/{post_id}", headers=author)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        # The unique key means one user has exactly one final vote, not one row
        # per fast click. Which side wins is intentionally timing-dependent.
        assert body["like_count"] + body["dislike_count"] == 1


async def test_rapid_random_forum_actions_preserve_valid_state(
    file_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A deterministic button-mash mix returns client responses, never 500s."""
    actions = 100
    monkeypatch.setattr(settings, "rate_limit_vote_max", actions + 1)
    rng = random.Random(20260825)

    async with _concurrent_client(file_session_factory, monkeypatch) as client:
        author = await signup_headers(client, "random-author@example.com")
        voter = await signup_headers(client, "random-voter@example.com")
        created = await client.post(
            "/forum/posts",
            json={"title": "random target", "body": "button-mash target"},
            headers=author,
        )
        assert created.status_code == 201, created.text
        post_id = created.json()["id"]

        selected = [rng.choice(("detail", "list", "totals", "vote")) for _ in range(actions)]

        async def press(action: str) -> httpx.Response:
            if action == "detail":
                return await client.get(f"/forum/posts/{post_id}", headers=voter)
            if action == "list":
                return await client.get("/forum/posts", headers=voter)
            if action == "totals":
                return await client.get("/forum/me/vote-totals", headers=voter)
            return await client.put(
                f"/forum/posts/{post_id}/vote",
                json={"value": rng.choice((-1, 1))},
                headers=voter,
            )

        responses = await asyncio.gather(*(press(action) for action in selected))
        assert all(response.status_code == 200 for response in responses), [
            (response.status_code, response.text) for response in responses
        ]

        detail = await client.get(f"/forum/posts/{post_id}", headers=author)
        assert detail.status_code == 200, detail.text
        body = detail.json()
        # All writes came from one voter, so the unique vote key permits at
        # most one stored vote after an arbitrary request ordering.
        assert body["like_count"] + body["dislike_count"] <= 1
