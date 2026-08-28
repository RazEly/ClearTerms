"""Unit tests for dependency-aware readiness aggregation."""

import pytest
from pydantic import SecretStr

from app.core.config import settings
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


async def test_openrouter_readiness_uses_ollama_when_the_primary_is_down(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "openrouter_api_key", SecretStr("test-key"))
    checked: list[str] = []

    def unavailable_openrouter() -> None:
        raise OSError("provider unavailable")

    def available_ollama(model_name: str) -> None:
        checked.append(model_name)

    monkeypatch.setattr(readiness, "_openrouter_probe", unavailable_openrouter)
    monkeypatch.setattr(readiness, "_ollama_probe", available_ollama)

    await readiness._model_provider()

    assert checked == [settings.ollama_fallback_model]
