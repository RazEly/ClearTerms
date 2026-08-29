"""System/E2E coverage for the production-like Docker Compose stack.

This is deliberately pytest, rather than a CI-only shell check: plain
``uv run pytest`` starts it, exercises the public frontend route, and tears it
down. Its dynamic host-port mappings keep it isolated from a developer's usual
Compose stack.
"""

import os
import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = [pytest.mark.system, pytest.mark.slow]


def _compose(project_name: str, environment: dict[str, str], *args: str) -> str:
    """Run Docker Compose for this test's isolated project."""
    result = subprocess.run(
        ["docker", "compose", "--project-name", project_name, *args],
        cwd=ROOT,
        env=environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=900,
    )
    return result.stdout.strip()


@pytest.fixture(scope="module")
def compose_stack() -> Iterator[str]:
    """Start a clean Compose stack and yield its dynamically assigned web URL."""
    if not shutil.which("docker"):
        pytest.fail("Docker is required for the Compose E2E suite", pytrace=False)

    project_name = f"clearterms-e2e-{uuid.uuid4().hex[:12]}"
    environment = os.environ.copy()
    # Never consume a developer's root .env OpenRouter credentials. The E2E
    # stack must prove its self-contained Ollama path, and every published port
    # is dynamically allocated so it can run alongside a normal local stack.
    environment.update(
        {
            "CLEARTERMS_OPENROUTER_API_KEY": "",
            "CLEARTERMS_AGENT_MODEL": "qwen2.5:0.5b",
            "CLEARTERMS_MODEL_VERSION": "qwen2.5-0.5b-v1",
            "CLEARTERMS_OLLAMA_FALLBACK_MODEL": "qwen2.5:0.5b",
            "CLEARTERMS_OLLAMA_FALLBACK_MODEL_VERSION": "qwen2.5-0.5b-v1-fallback",
            "CLEARTERMS_DB_PORT": "0",
            "CLEARTERMS_MINIO_PORT": "0",
            "CLEARTERMS_MINIO_CONSOLE_PORT": "0",
            "CLEARTERMS_OLLAMA_PORT": "0",
            "CLEARTERMS_BACKEND_PORT": "0",
            "CLEARTERMS_FRONTEND_PORT": "0",
        }
    )
    try:
        _compose(project_name, environment, "up", "--detach", "--build")
        deadline = time.monotonic() + 600
        while True:
            try:
                frontend_port = _compose(
                    project_name, environment, "port", "frontend", "8080"
                )
            except subprocess.CalledProcessError:
                if time.monotonic() >= deadline:
                    pytest.fail(
                        "Compose frontend did not publish a port within 600 seconds",
                        pytrace=False,
                    )
                time.sleep(1)
                continue
            if frontend_port:
                break
        yield f"http://{frontend_port}"
    finally:
        _compose(
            project_name,
            environment,
            "down",
            "--volumes",
            "--remove-orphans",
        )


def _wait_until_ready(client: httpx.Client, base_url: str) -> None:
    deadline = time.monotonic() + 600
    while time.monotonic() < deadline:
        try:
            response = client.get(f"{base_url}/api/ready")
            if response.status_code == 200 and response.json().get("status") == "ready":
                return
        except httpx.HTTPError:
            pass
        time.sleep(1)
    pytest.fail("Compose backend did not become ready within 600 seconds", pytrace=False)


def test_compose_stack_serves_the_frontend_and_analyzes_a_document(
    compose_stack: str,
) -> None:
    """Exercise frontend -> nginx proxy -> API -> queue -> Ollama -> database."""
    with httpx.Client(timeout=600) as client:
        frontend = client.get(f"{compose_stack}/")
        assert frontend.status_code == 200
        assert "<title>ClearTerms</title>" in frontend.text

        _wait_until_ready(client, compose_stack)
        signup = client.post(
            f"{compose_stack}/api/auth/signup",
            json={"email": "e2e@example.com", "password": "e2e-password"},
        )
        assert signup.status_code == 201, signup.text
        access_token = signup.json()["access_token"]

        analyzed = client.post(
            f"{compose_stack}/api/analyze",
            headers={"Authorization": f"Bearer {access_token}"},
            json={
                "text": "These terms define an account and may be changed with notice.",
                "url": "https://example.test/terms",
            },
        )
        assert analyzed.status_code == 200, analyzed.text
        analysis_id = analyzed.json()["analysis_id"]

        detail = client.get(
            f"{compose_stack}/api/analyses/{analysis_id}",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        assert detail.status_code == 200, detail.text
        assert detail.json()["id"] == analysis_id
        assert len(detail.json()["scores"]) == 6
