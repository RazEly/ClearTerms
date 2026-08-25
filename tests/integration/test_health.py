"""Integration tests for separate liveness and readiness endpoints."""

import httpx
import pytest

from app.services import readiness


async def test_health_is_liveness_only(client: httpx.AsyncClient) -> None:
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


async def test_ready_returns_dependency_statuses(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def healthy() -> tuple[bool, dict[str, str]]:
        return True, {"database": "ok", "storage": "ok", "model_provider": "ok"}

    monkeypatch.setattr(readiness, "check", healthy)
    response = await client.get("/ready")
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


async def test_ready_returns_503_without_leaking_dependency_errors(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def unhealthy() -> tuple[bool, dict[str, str]]:
        return False, {
            "database": "ok",
            "storage": "unavailable",
            "model_provider": "ok",
        }

    monkeypatch.setattr(readiness, "check", unhealthy)
    response = await client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {
        "status": "not_ready",
        "checks": {"database": "ok", "storage": "unavailable", "model_provider": "ok"},
    }
