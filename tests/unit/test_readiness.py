"""Unit tests for dependency-aware readiness aggregation."""

import pytest

from app.services import readiness


async def test_readiness_is_true_when_every_dependency_is_healthy(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def healthy() -> None:
        return None

    monkeypatch.setattr(readiness, "_database", healthy)
    monkeypatch.setattr(readiness, "_storage", healthy)
    monkeypatch.setattr(readiness, "_model_provider", healthy)

    is_ready, checks = await readiness.check()
    assert is_ready is True
    assert checks == {
        "database": "ok",
        "storage": "ok",
        "model_provider": "ok",
    }


async def test_readiness_is_false_when_a_dependency_is_unavailable(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def healthy() -> None:
        return None

    async def unavailable() -> None:
        raise OSError("storage unavailable")

    monkeypatch.setattr(readiness, "_database", healthy)
    monkeypatch.setattr(readiness, "_storage", unavailable)
    monkeypatch.setattr(readiness, "_model_provider", healthy)

    is_ready, checks = await readiness.check()
    assert is_ready is False
    assert checks == {
        "database": "ok",
        "storage": "unavailable",
        "model_provider": "ok",
    }
