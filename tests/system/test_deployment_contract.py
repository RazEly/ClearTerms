"""Regression checks for the private CPU/GPU Docker deployment contract."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
COMPOSE = (ROOT / "docker-compose.yml").read_text()
GPU_COMPOSE = (ROOT / "docker-compose.gpu.yml").read_text()
BACKEND_DOCKERFILE = (ROOT / "backend" / "Dockerfile").read_text()
RUN_SCRIPT = (ROOT / "run.sh").read_text()
DEPLOY_SCRIPT = (ROOT / "scripts" / "deploy-vm.sh").read_text()
NGINX_CONFIG = (ROOT / "frontend" / "nginx.conf").read_text()
VITE_CONFIG = (ROOT / "frontend" / "vite.config.ts").read_text()
STORAGE = (ROOT / "backend" / "app" / "core" / "storage.py").read_text()
pytestmark = pytest.mark.system


def test_base_stack_is_private_and_cpu_compatible() -> None:
    """All host ports are loopback-only; CPU defaults and GPU are opt-in."""
    for mapping in (
        '${CLEARTERMS_DB_BIND_ADDRESS:-127.0.0.1}:${CLEARTERMS_DB_PORT:-5432}:5432',
        '${CLEARTERMS_MINIO_CONSOLE_BIND_ADDRESS:-127.0.0.1}:${CLEARTERMS_MINIO_CONSOLE_PORT:-9001}:9001',
        '${CLEARTERMS_OLLAMA_BIND_ADDRESS:-127.0.0.1}:${CLEARTERMS_OLLAMA_PORT:-11434}:11434',
        '${CLEARTERMS_BACKEND_BIND_ADDRESS:-127.0.0.1}:${CLEARTERMS_BACKEND_PORT:-8000}:8000',
    ):
        assert mapping in COMPOSE
    assert (
        '${CLEARTERMS_MINIO_BIND_ADDRESS:-127.0.0.1}:'
        '${CLEARTERMS_MINIO_PORT:-9000}:9000'
    ) in COMPOSE
    assert (
        '${CLEARTERMS_FRONTEND_BIND_ADDRESS:-127.0.0.1}:'
        '${CLEARTERMS_FRONTEND_PORT:-5173}:8080'
    ) in COMPOSE
    assert "CLEARTERMS_S3_PUBLIC_ENDPOINT_URL:-http://localhost:5173" in COMPOSE
    assert "driver: nvidia" not in COMPOSE
    assert "driver: nvidia" in GPU_COMPOSE
    assert "CLEARTERMS_JWT_SECRET: ${CLEARTERMS_JWT_SECRET:-dev-jwt-secret-" in COMPOSE
    assert "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-dev-password}" in COMPOSE
    assert "MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD:-dev-password}" in COMPOSE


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
    assert 'runtime="gpu"' in DEPLOY_SCRIPT
    assert "gpu)" in DEPLOY_SCRIPT
    assert "cpu)" in DEPLOY_SCRIPT
    assert "compose_files+=(-f docker-compose.gpu.yml)" in DEPLOY_SCRIPT


def test_public_mode_is_explicit_and_only_changes_frontend_origin() -> None:
    """CD must opt in with a valid IP; MinIO remains private and config is transient."""
    assert "--public-ip" in DEPLOY_SCRIPT
    assert "is_ipv4()" in DEPLOY_SCRIPT
    assert "CLEARTERMS_FRONTEND_BIND_ADDRESS=0.0.0.0" in DEPLOY_SCRIPT
    assert "CLEARTERMS_FRONTEND_PORT=80" in DEPLOY_SCRIPT
    assert "CLEARTERMS_MINIO_BIND_ADDRESS=0.0.0.0" not in DEPLOY_SCRIPT
    assert 'CLEARTERMS_S3_PUBLIC_ENDPOINT_URL="http://${public_ip}"' in DEPLOY_SCRIPT
    assert "CLEARTERMS_FORCE_UNIQUE_COMPOSE_SECRETS=1" in DEPLOY_SCRIPT
    assert "set_compose_env \"CLEARTERMS_FRONTEND_BIND_ADDRESS\"" not in DEPLOY_SCRIPT


def test_openrouter_cd_values_reach_the_backend_without_becoming_defaults() -> None:
    assert "CLEARTERMS_OPENROUTER_API_KEY: ${CLEARTERMS_OPENROUTER_API_KEY:-}" in COMPOSE
    assert "CLEARTERMS_AGENT_MODEL: ${CLEARTERMS_AGENT_MODEL:-qwen2.5:0.5b}" in COMPOSE
    assert "CLEARTERMS_MODEL_VERSION: ${CLEARTERMS_MODEL_VERSION:-qwen2.5-0.5b-v1}" in COMPOSE
    assert "CLEARTERMS_OLLAMA_FALLBACK_MODEL:" in COMPOSE
    assert "CLEARTERMS_OLLAMA_FALLBACK_MODEL_VERSION:" in COMPOSE
    assert 'exec ollama pull "$$OLLAMA_FALLBACK_MODEL"' in COMPOSE
    assert "CLEARTERMS_OPENROUTER_API_KEY" in DEPLOY_SCRIPT
    assert "CLEARTERMS_OPENROUTER_API_KEY" in (ROOT / ".github/workflows/cd.yml").read_text()


def _render_compose(environment_updates: dict[str, str]) -> dict[str, object]:
    if not shutil.which("docker"):
        pytest.fail("Docker is required to render the Compose contract", pytrace=False)
    environment = os.environ.copy()
    environment.update(
        {
            "CLEARTERMS_JWT_SECRET": "a" * 64,
            "POSTGRES_PASSWORD": "b" * 64,
            "MINIO_ROOT_PASSWORD": "c" * 64,
        }
    )
    environment.update(environment_updates)
    result = subprocess.run(
        ["docker", "compose", "config", "--format", "json"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        env=environment,
    )
    return json.loads(result.stdout)


def _port(service: dict[str, object], target: int) -> dict[str, object]:
    ports = service["ports"]
    assert isinstance(ports, list)
    for port in ports:
        assert isinstance(port, dict)
        if port.get("target") == target:
            return port
    raise AssertionError(f"No port mapping for target {target}")


def test_rendered_public_compose_exposes_only_http() -> None:
    rendered = _render_compose(
        {
            "CLEARTERMS_FRONTEND_BIND_ADDRESS": "0.0.0.0",
            "CLEARTERMS_FRONTEND_PORT": "80",
            "CLEARTERMS_S3_PUBLIC_ENDPOINT_URL": "http://203.0.113.10",
        }
    )
    services = rendered["services"]
    assert isinstance(services, dict)

    frontend = services["frontend"]
    minio = services["minio"]
    backend = services["backend"]
    assert isinstance(frontend, dict)
    assert isinstance(minio, dict)
    assert isinstance(backend, dict)
    assert str(_port(frontend, 8080)["published"]) == "80"
    assert _port(frontend, 8080)["host_ip"] == "0.0.0.0"
    assert str(_port(minio, 9000)["published"]) == "9000"
    assert _port(minio, 9000)["host_ip"] == "127.0.0.1"
    assert _port(minio, 9001)["host_ip"] == "127.0.0.1"
    assert _port(backend, 8000)["host_ip"] == "127.0.0.1"


def test_same_origin_media_proxy_preserves_the_signed_host_in_all_frontends() -> None:
    """Neither development nor production should send browsers directly to MinIO."""
    assert "location /media/" in NGINX_CONFIG
    assert "proxy_pass http://minio:9000/;" in NGINX_CONFIG
    assert "proxy_set_header Host $http_host;" in NGINX_CONFIG
    assert "'/media':" in VITE_CONFIG
    assert "target: 'http://localhost:9000'" in VITE_CONFIG
    assert "return _with_media_prefix(url, settings.s3_public_media_path)" in STORAGE


def test_host_dev_mode_reuses_compose_credentials() -> None:
    """Host Uvicorn must not fall back to a different DB/MinIO password."""
    assert "compose_service_env db POSTGRES_PASSWORD" in RUN_SCRIPT
    assert "compose_service_env minio MINIO_ROOT_USER" in RUN_SCRIPT
    assert "compose_service_env minio MINIO_ROOT_PASSWORD" in RUN_SCRIPT
    assert "CLEARTERMS_DATABASE_URL" in RUN_SCRIPT
    assert "CLEARTERMS_S3_SECRET_KEY" in RUN_SCRIPT


def test_compose_entrypoints_generate_and_persist_secrets(tmp_path: Path) -> None:
    """A first run writes random values once; restarts use exactly those values."""
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    (project / ".env.example").write_text(
        "CLEARTERMS_JWT_SECRET=\nPOSTGRES_PASSWORD=\nMINIO_ROOT_PASSWORD=\n"
    )
    shutil.copy2(ROOT / "scripts" / "lib-common.sh", scripts / "lib-common.sh")
    environment = os.environ.copy()
    for name in ("CLEARTERMS_JWT_SECRET", "POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD"):
        environment.pop(name, None)

    subprocess.run(
        ["bash", "-c", ". scripts/lib-common.sh; ensure_compose_secrets"],
        check=True,
        cwd=project,
        env=environment,
    )
    first = (project / ".env").read_text()
    subprocess.run(
        ["bash", "-c", ". scripts/lib-common.sh; ensure_compose_secrets"],
        check=True,
        cwd=project,
        env=environment,
    )
    second = (project / ".env").read_text()

    assert first == second
    values = dict(line.split("=", 1) for line in first.splitlines())
    for name in ("CLEARTERMS_JWT_SECRET", "POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD"):
        assert re.fullmatch(r"[0-9a-f]{64}", values[name])


def test_vm_secret_bootstrap_replaces_local_defaults_before_first_start(tmp_path: Path) -> None:
    project = tmp_path / "project"
    scripts = project / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy2(ROOT / ".env.example", project / ".env.example")
    shutil.copy2(ROOT / "scripts" / "lib-common.sh", scripts / "lib-common.sh")
    environment = os.environ.copy()
    environment["CLEARTERMS_FORCE_UNIQUE_COMPOSE_SECRETS"] = "1"
    for name in ("CLEARTERMS_JWT_SECRET", "POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD"):
        environment.pop(name, None)

    subprocess.run(
        ["bash", "-c", ". scripts/lib-common.sh; ensure_compose_secrets"],
        check=True,
        cwd=project,
        env=environment,
    )
    values = dict(
        line.split("=", 1)
        for line in (project / ".env").read_text().splitlines()
        if "=" in line and not line.lstrip().startswith("#")
    )
    for name in ("CLEARTERMS_JWT_SECRET", "POSTGRES_PASSWORD", "MINIO_ROOT_PASSWORD"):
        assert re.fullmatch(r"[0-9a-f]{64}", values[name])
        assert not values[name].startswith("dev-")


def test_bash_startup_paths_share_the_secret_bootstrap() -> None:
    """The VM and optional Bash helpers use one audited secret implementation."""
    assert "ensure_compose_secrets" in RUN_SCRIPT
    assert "ensure_compose_secrets" in DEPLOY_SCRIPT
