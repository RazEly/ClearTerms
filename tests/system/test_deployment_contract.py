"""Regression checks for the private CPU/GPU Docker deployment contract."""

from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "docker-compose.yml").read_text()
GPU_COMPOSE = (ROOT / "docker-compose.gpu.yml").read_text()
DEPLOY_SCRIPT = (ROOT / "scripts" / "deploy-vm.sh").read_text()
BACKEND_DOCKERFILE = (ROOT / "backend" / "Dockerfile").read_text()
RUN_SCRIPT = (ROOT / "run.sh").read_text()

pytestmark = pytest.mark.system


def test_base_stack_is_private_and_cpu_compatible() -> None:
    """Host ports default to loopback; direct web/media access is opt-in."""
    for mapping in (
        "127.0.0.1:5432:5432",
        "127.0.0.1:9001:9001",
        "127.0.0.1:11434:11434",
        "127.0.0.1:8000:8000",
    ):
        assert mapping in COMPOSE
    assert "${CLEARTERMS_MEDIA_BIND_ADDRESS:-127.0.0.1}:9000:9000" in COMPOSE
    assert "${CLEARTERMS_WEB_BIND_ADDRESS:-127.0.0.1}:5173:8080" in COMPOSE
    assert "${CLEARTERMS_S3_PUBLIC_ENDPOINT_URL:-http://localhost:9000}" in COMPOSE
    assert "driver: nvidia" not in COMPOSE
    assert "driver: nvidia" in GPU_COMPOSE
    assert "CLEARTERMS_JWT_SECRET: ${CLEARTERMS_JWT_SECRET:-" in COMPOSE
    assert "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-" in COMPOSE
    assert "MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD:-" in COMPOSE


def test_backend_waits_for_one_shot_setup_jobs() -> None:
    """Fresh volumes receive schema and private-bucket setup before serving."""
    assert "migrate:" in COMPOSE
    assert "createbucket:" in COMPOSE
    assert COMPOSE.count("condition: service_completed_successfully") >= 3
    assert "mc anonymous set none local/clearterms-media" in COMPOSE
    assert "alembic upgrade head" not in BACKEND_DOCKERFILE
    assert '"uvicorn"' in BACKEND_DOCKERFILE


def test_migration_reuses_the_backend_image_instead_of_rebuilding() -> None:
    """The release job and API cannot drift into differently built images."""
    migration = COMPOSE.split("  migrate:", maxsplit=1)[1].split(
        "  backend:", maxsplit=1
    )[0]
    assert "image: *backend-image" in migration
    assert "build:" not in migration


def test_ollama_model_pull_waits_once_without_a_recurring_healthcheck() -> None:
    """Startup waits for Ollama without filling its access log forever."""
    ollama = COMPOSE.split("  ollama:", maxsplit=1)[1].split(
        "  # One-shot: pull", maxsplit=1
    )[0]
    pull = COMPOSE.split("  ollama-pull:", maxsplit=1)[1].split(
        "  # One-shot schema", maxsplit=1
    )[0]

    assert "healthcheck:" not in ollama
    assert "condition: service_started" in pull
    assert "until ollama list >/dev/null 2>&1" in pull
    assert '"$$attempt" -ge 60' in pull


def test_frontend_does_not_make_the_backend_poll_itself_forever() -> None:
    """Nginx can start after the backend container without a Docker liveness loop."""
    frontend = COMPOSE.split("  frontend:", maxsplit=1)[1]

    assert "HEALTHCHECK" not in BACKEND_DOCKERFILE
    assert "condition: service_started" in frontend


def test_deploy_script_exposes_explicit_cpu_and_gpu_modes() -> None:
    """A machine without NVIDIA can choose CPU mode without the GPU overlay."""
    assert 'runtime="${1:-gpu}"' in DEPLOY_SCRIPT
    assert "gpu)" in DEPLOY_SCRIPT
    assert "cpu)" in DEPLOY_SCRIPT
    assert "compose_files+=(-f docker-compose.gpu.yml)" in DEPLOY_SCRIPT


def test_host_dev_mode_reuses_compose_credentials() -> None:
    """Host Uvicorn must not fall back to a different DB/MinIO password."""
    assert "compose_service_env db POSTGRES_PASSWORD" in RUN_SCRIPT
    assert "compose_service_env minio MINIO_ROOT_USER" in RUN_SCRIPT
    assert "compose_service_env minio MINIO_ROOT_PASSWORD" in RUN_SCRIPT
    assert "CLEARTERMS_DATABASE_URL" in RUN_SCRIPT
    assert "CLEARTERMS_S3_SECRET_KEY" in RUN_SCRIPT
