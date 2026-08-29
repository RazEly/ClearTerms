"""Integration tests: login and analyze rate limiting (routes wired)."""


import httpx
import pytest
from starlette.requests import Request

from app.api.deps import client_ip
from app.core.config import settings
from app.services import auth
from app.services import rate_limit as rate_limit_service
from tests.conftest import signup_headers
from tests.integration.factories import ANALYZE_BODY, POST_BODY

# --- rate limiting ---
#
# The default `client` gives each request its own committing session, so the
# limiter's independent counter session sees request boundaries. The
# transaction-boundary property (a failed request still counts) is proven at
# the service tier in unit/test_rate_limit.py; here we prove route wiring.


def _request_from(peer_ip: str, forwarded_for: str | None = None) -> Request:
    headers = [] if forwarded_for is None else [(b"x-forwarded-for", forwarded_for.encode())]
    return Request(
        {
            "type": "http",
            "method": "GET",
            "path": "/",
            "headers": headers,
            "client": (peer_ip, 12345),
            "server": ("testserver", 80),
            "scheme": "http",
        }
    )


def test_client_ip_uses_forwarded_address_only_for_a_trusted_proxy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request = _request_from("172.23.0.6", "203.0.113.7")

    monkeypatch.setattr(settings, "trust_proxy_headers", False)
    assert client_ip(request) == "172.23.0.6"

    monkeypatch.setattr(settings, "trust_proxy_headers", True)
    assert client_ip(request) == "203.0.113.7"
    assert client_ip(_request_from("172.23.0.6", "203.0.113.7, 198.51.100.1")) == "172.23.0.6"


async def test_login_is_rate_limited_per_ip(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_login_max", 3)
    await signup_headers(client, "rl@example.com", "s3cretpass")
    creds = {"username": "rl@example.com", "password": "s3cretpass"}

    for _ in range(3):
        ok = await client.post("/auth/login", data=creds)
        assert ok.status_code == 200, ok.text

    limited = await client.post("/auth/login", data=creds)
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


async def test_analyze_is_rate_limited_per_user(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_analyze_max", 2)
    headers = await signup_headers(client, "rlu@example.com", "s3cretpass")
    user_id = auth.decode_access_token(headers["Authorization"].removeprefix("Bearer "))

    # Fill this user's analyze window to the limit directly — the same limiter the
    # route uses, so buckets match — without invoking the (slow) agent.
    for _ in range(2):
        await rate_limit_service.enforce(
            "analyze",
            str(user_id),
            settings.rate_limit_analyze_max,
            settings.rate_limit_analyze_window_seconds,
        )

    # The next /analyze trips the limiter in the dependency, before the agent runs.
    limited = await client.post(
        "/analyze", json=ANALYZE_BODY, headers=headers
    )
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers


async def test_signup_is_rate_limited_per_ip(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "rate_limit_signup_max", 1)
    first = await client.post(
        "/auth/signup", json={"email": "signup-one@example.com", "password": "s3cretpass"}
    )
    second = await client.post(
        "/auth/signup", json={"email": "signup-two@example.com", "password": "s3cretpass"}
    )
    assert first.status_code == 201, first.text
    assert second.status_code == 429
    assert "Retry-After" in second.headers


async def test_forum_and_state_writes_are_rate_limited_per_user(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    headers = await signup_headers(client, "writes@example.com", "s3cretpass")
    monkeypatch.setattr(settings, "rate_limit_post_max", 1)
    first_post = await client.post("/forum/posts", json=POST_BODY, headers=headers)
    second_post = await client.post("/forum/posts", json=POST_BODY, headers=headers)
    assert first_post.status_code == 201, first_post.text
    assert second_post.status_code == 429

    monkeypatch.setattr(settings, "rate_limit_state_write_max", 1)
    payload = {"items": [{"category": "arbitration", "enabled": False}]}
    first_preferences = await client.put("/preferences", json=payload, headers=headers)
    second_preferences = await client.put("/preferences", json=payload, headers=headers)
    assert first_preferences.status_code == 200, first_preferences.text
    assert second_preferences.status_code == 429
