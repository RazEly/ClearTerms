"""Deliberately malformed inputs must fail closed with a client error, never 500."""

import httpx
import pytest

from app.core.config import settings

pytestmark = pytest.mark.security


async def test_malformed_signup_bodies_are_rejected_cleanly(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JSON type confusion and malformed syntax cannot reach auth internals."""
    malformed_bodies: list[object] = [
        None,
        [],
        "not an object",
        {"email": None, "password": "hunter2!"},
        {"email": ["user@example.com"], "password": "hunter2!"},
        {"email": "not-an-email", "password": "hunter2!"},
        {"email": "user@example.com", "password": {"nested": "object"}},
        {"email": "\x00@example.com", "password": "hunter2!"},
    ]
    # The limiter runs before body parsing, so leave headroom for the whole
    # hostile-input corpus; each input must reach validation rather than 429.
    monkeypatch.setattr(settings, "rate_limit_signup_max", len(malformed_bodies) + 1)

    for body in malformed_bodies:
        response = await client.post("/auth/signup", json=body)
        assert response.status_code == 422, (body, response.status_code, response.text)

    invalid_json = await client.post(
        "/auth/signup",
        content=b'{"email":',
        headers={"Content-Type": "application/json"},
    )
    assert invalid_json.status_code == 422


async def test_hostile_cursors_and_path_values_never_become_server_errors(
    client: httpx.AsyncClient, auth_headers: dict[str, str]
) -> None:
    """Tampered pagination and ids must be rejected before database queries."""
    malicious_cursors = [
        "' OR 1=1 --",
        "../../etc/passwd",
        "not-base64!",
        "A" * 10_000,
    ]
    for cursor in malicious_cursors:
        response = await client.get(
            "/history", params={"cursor": cursor}, headers=auth_headers
        )
        assert response.status_code == 400, (cursor[:40], response.status_code)

    for path in ("-1", "0", "not-an-integer", "999999999999999999999999"):
        response = await client.get(f"/forum/posts/{path}", headers=auth_headers)
        assert response.status_code in {404, 422}
