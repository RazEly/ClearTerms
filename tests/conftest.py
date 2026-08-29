"""Shared pytest fixtures.

Run from backend/ so the editable install resolves `app`:

    uv run --project backend pytest

Use ``--fast`` for the local subset, which deselects real-model, Compose, and
stress tests before fixtures are set up.

Tests run against a real PostgreSQL database in a throwaway container
(testcontainers), matching production — no SQLite, so dialect differences (FK
enforcement, type semantics) can't hide until runtime. One container is started
per test session; the schema is built once from the ORM metadata. Per-test
isolation comes from wrapping every test in an outer transaction that is always
rolled back, so tests never see each other's rows and the schema is never rebuilt.

The `client` fixture uses the production request dependency with a fresh
session for every request. Its factory is patched onto the per-test transaction,
so commits are visible across request boundaries but the outer rollback still
isolates the test. `analysis_client` adds the queue lifecycle only for tests
that actually submit analysis jobs, because httpx.ASGITransport does not run
FastAPI's lifespan.
"""

import asyncio
import functools
import json
import os
import shutil
import subprocess
import urllib.error
import urllib.request
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import httpx
import pytest
import pytest_asyncio
from pydantic import SecretStr
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncConnection,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from testcontainers.community.postgres import PostgresContainer

from app.agent import classifier
from app.core import storage as storage_module
from app.core.config import settings
from app.db import engine as engine_module
from app.main import app

# Importing Base from app.models (rather than app.models.base) also registers
# every table on Base.metadata, which create_all below depends on.
from app.models import Base

# Every tier hits a real agent — no fakes — against a tiny instruct model, so a
# full run stays within a practical local/CI budget. Override with
# CLEARTERMS_TEST_AGENT_MODEL if you prefer another small model you already have
# pulled.
LIGHT_MODEL = os.environ.get("CLEARTERMS_TEST_AGENT_MODEL", "qwen2.5:0.5b")
_TEST_OLLAMA_PROJECT = "clearterms-pytest-ollama"
_test_ollama_environment: dict[str, str] | None = None


def pytest_addoption(parser: pytest.Parser) -> None:
    """Register ClearTerms' fast local-feedback mode."""
    group = parser.getgroup("clearterms")
    group.addoption(
        "--fast",
        action="store_true",
        help="deselect slow, stress, and real-model tests",
    )


def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Deselect tests that need Docker, a model, or sustained load for --fast."""
    if not config.getoption("--fast"):
        return

    excluded_markers = {"slow", "stress", "needs_ollama"}
    selected = [
        item
        for item in items
        if not any(item.get_closest_marker(marker) for marker in excluded_markers)
    ]
    deselected = [item for item in items if item not in selected]
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected


def _ollama_has_model_at(base_url: str, model: str) -> bool:
    """Probe an Ollama endpoint without caching a transient startup failure."""
    try:
        with urllib.request.urlopen(
            f"{base_url.rstrip('/')}/api/tags", timeout=3
        ) as response:
            tags = json.load(response)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return False
    return any(item.get("name") == model for item in tags.get("models", []))


def _test_compose(*args: str) -> str:
    """Run the small Compose-owned Ollama dependency for the pytest suite."""
    assert _test_ollama_environment is not None
    result = subprocess.run(
        ["docker", "compose", "--project-name", _TEST_OLLAMA_PROJECT, *args],
        cwd=Path(__file__).resolve().parents[1],
        env=_test_ollama_environment,
        check=True,
        capture_output=True,
        text=True,
        timeout=900,
    )
    return result.stdout.strip()


@pytest.fixture(scope="session")
def ensure_ollama() -> Iterator[None]:
    """Provision the light model only for a test that explicitly needs it.

    A focused unit test must not start Docker merely because the repository also
    contains real-agent coverage. The fixture is session-scoped, so a full run
    still provisions at most one Compose-owned Ollama service.
    """
    if _ollama_has_model_at(settings.ollama_base_url, LIGHT_MODEL):
        yield
        return
    if not shutil.which("docker"):
        raise pytest.UsageError(
            "A real-agent test requires Docker or a reachable Ollama with "
            f"{LIGHT_MODEL!r} at {settings.ollama_base_url}."
        )

    global _test_ollama_environment
    _test_ollama_environment = os.environ.copy()
    _test_ollama_environment.update(
        {
            "CLEARTERMS_OLLAMA_PORT": "0",
            "CLEARTERMS_OLLAMA_FALLBACK_MODEL": LIGHT_MODEL,
        }
    )
    try:
        try:
            _test_compose("up", "--detach", "ollama")
            _test_compose("run", "--rm", "ollama-pull")
            endpoint = _test_compose("port", "ollama", "11434")
        except subprocess.CalledProcessError as error:
            detail = error.stderr.strip() or error.stdout.strip()
            raise pytest.UsageError(
                f"Could not provision test Ollama: {detail}"
            ) from error

        settings.ollama_base_url = f"http://{endpoint}"
        classifier.build_agent.cache_clear()
        classifier.build_ollama_fallback_agent.cache_clear()
        ollama_has_model.cache_clear()
        yield
    finally:
        if _test_ollama_environment is not None:
            try:
                _test_compose("down", "--volumes", "--remove-orphans")
            except subprocess.CalledProcessError:
                # Preserve the test result; the next run's `up` can recover
                # any container Docker left behind.
                pass


@pytest.fixture(autouse=True)
def light_agent() -> Iterator[None]:
    """Point the agent at a small, fast model for every test tier.

    The slow tier still makes real model calls, but uses the same known local
    test model so plain ``uv run pytest`` never uses a developer's OpenRouter
    credentials. ``build_agent`` is ``lru_cache``d and reads the configuration
    once, so the cache is cleared around the override.
    """
    original_model = settings.agent_model
    original_version = settings.model_version
    original_openrouter_api_key = settings.openrouter_api_key
    settings.agent_model = LIGHT_MODEL
    settings.model_version = f"test-{LIGHT_MODEL}"
    settings.openrouter_api_key = SecretStr("")
    classifier.build_agent.cache_clear()
    classifier.build_ollama_fallback_agent.cache_clear()
    try:
        yield
    finally:
        settings.agent_model = original_model
        settings.model_version = original_version
        settings.openrouter_api_key = original_openrouter_api_key
        classifier.build_agent.cache_clear()
        classifier.build_ollama_fallback_agent.cache_clear()


@functools.cache
def ollama_has_model(model: str) -> bool:
    """True if Ollama is up and ``model`` is pulled. Cached per model name.

    The lazy ``ensure_ollama`` fixture provisions the model through Docker
    when a marked test needs it and a host instance is unavailable.
    """
    return _ollama_has_model_at(settings.ollama_base_url, model)


@pytest.fixture(autouse=True)
def _skip_without_ollama(request: pytest.FixtureRequest) -> None:
    """Provision and require the light model for marked real-agent tests."""
    if request.node.get_closest_marker("needs_ollama"):
        request.getfixturevalue("ensure_ollama")
        if ollama_has_model(LIGHT_MODEL):
            return
        pytest.fail(
            f"Ollama not reachable at {settings.ollama_base_url} "
            f"or light model {LIGHT_MODEL!r} not pulled",
            pytrace=False,
        )


@pytest.fixture(scope="session")
def postgres_url() -> Iterator[str]:
    """One Postgres container for the whole session, schema created once.

    A sync fixture: it drives async setup through a throwaway ``asyncio.run`` so
    it doesn't pin an event loop that the (function-scoped) async fixtures would
    then have to share — every engine below is created and used within a single
    loop, which asyncpg requires.
    """
    with PostgresContainer("postgres:16", driver="asyncpg") as pg:
        url = pg.get_connection_url()

        async def _create_schema() -> None:
            engine = create_async_engine(url)
            try:
                async with engine.begin() as conn:
                    await conn.run_sync(Base.metadata.create_all)
            finally:
                await engine.dispose()

        asyncio.run(_create_schema())
        yield url


@pytest_asyncio.fixture
async def db_connection(postgres_url: str) -> AsyncIterator[AsyncConnection]:
    """A connection inside an outer transaction that is always rolled back.

    This is the per-test isolation boundary: sessions below bind to this
    connection with ``join_transaction_mode="create_savepoint"``, so their
    commits land on savepoints within this transaction and the final rollback
    wipes everything the test wrote. The schema (created once per session)
    survives because it was committed before this transaction began.
    """
    engine = create_async_engine(postgres_url)
    conn = await engine.connect()
    trans = await conn.begin()
    try:
        yield conn
    finally:
        await trans.rollback()
        await conn.close()
        await engine.dispose()


@pytest_asyncio.fixture
async def session(db_connection: AsyncConnection) -> AsyncIterator[AsyncSession]:
    """An AsyncSession bound to the per-test transaction (rolled back at teardown)."""
    factory = async_sessionmaker(
        bind=db_connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    async with factory() as s:
        yield s


@pytest_asyncio.fixture
async def client(
    db_connection: AsyncConnection,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    """HTTP client with production-like, committing request sessions."""
    monkeypatch.setattr(
        engine_module,
        "SessionFactory",
        async_sessionmaker(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ),
    )
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


@pytest_asyncio.fixture
async def analysis_client(
    client: httpx.AsyncClient, db_connection: AsyncConnection
) -> AsyncIterator[httpx.AsyncClient]:
    """Start the analysis worker only for routes that submit analysis jobs."""
    from app.services.queue import queue

    worker_factory = async_sessionmaker(
        bind=db_connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    await queue.start(worker_factory, workers=1)
    try:
        yield client
    finally:
        await queue.stop()


async def signup_headers(
    client: httpx.AsyncClient, email: str, password: str = "hunter2!"
) -> dict[str, str]:
    resp = await client.post(
        "/auth/signup", json={"email": email, "password": password}
    )
    assert resp.status_code == 201, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest_asyncio.fixture
async def auth_headers(client: httpx.AsyncClient) -> dict[str, str]:
    return await signup_headers(client, "alice@example.com")


@pytest.fixture(autouse=True)
def fake_storage() -> Iterator[dict[str, bytes]]:
    """Replace object storage with an in-memory dict for every test.

    Tests that need to assert on stored objects can access ``fake_store`` by
    adding ``fake_storage`` to their parameter list. The store is cleared between
    tests because the fixture is function-scoped.
    """
    from app.services import media as media_module

    store: dict[str, bytes] = {}
    storage_module.set_fake_store(store)

    # Async processor stub: marks the attachment ready with placeholder keys.
    # Must be async so it can be awaited inside the existing event loop in tests;
    # asyncio.run() would fail with "loop already running".
    async def _fake_process(attachment_id: int) -> None:
        from app.db.engine import SessionFactory
        from app.db.repos import attachments as attachments_repo

        async with SessionFactory() as session:
            a = await attachments_repo.get(session, attachment_id)
            if a is None:
                return
            display_key = f"attachments/{attachment_id}/display.webp"
            thumb_key = f"attachments/{attachment_id}/thumb.webp"
            store[display_key] = b"fake-display"
            store[thumb_key] = b"fake-thumb"
            await attachments_repo.set_ready(
                session,
                attachment_id,
                display_key=display_key,
                thumbnail_key=thumb_key,
                width=640,
                height=480,
                duration_seconds=None,
            )
            await session.commit()

    media_module.set_processor(_fake_process)
    try:
        yield store
    finally:
        storage_module.set_fake_store(None)
        media_module.set_processor(None)


@pytest_asyncio.fixture
async def file_session_factory(
    postgres_url: str,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """A committing session factory on a throwaway Postgres database, one
    genuinely independent connection per session.

    The `session` fixture's savepoint harness binds every session to one shared
    connection, so a worker "opening its own session" would silently join the
    caller's transaction — hiding exactly the cross-session behaviour the queue
    has to get right, above all the insert race two concurrent jobs for the same
    text_hash run into (documents_repo.create resolves it with ON CONFLICT DO
    NOTHING + re-read, which is Postgres-specific). Testing that on SQLite would
    prove the wrong dialect, so this stays on Postgres: a private database,
    created and dropped per test, whose sessions really commit on independent
    pooled connections.
    """
    db_name = f"queue_test_{uuid.uuid4().hex}"

    async def _admin(sql: str) -> None:
        # CREATE/DROP DATABASE cannot run inside a transaction block, so drive
        # them on an AUTOCOMMIT connection to the container's default database.
        admin_engine = create_async_engine(postgres_url, isolation_level="AUTOCOMMIT")
        try:
            async with admin_engine.connect() as conn:
                await conn.execute(text(sql))
        finally:
            await admin_engine.dispose()

    await _admin(f'CREATE DATABASE "{db_name}"')
    db_url = f"{postgres_url.rsplit('/', 1)[0]}/{db_name}"
    engine = create_async_engine(db_url)
    try:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
        yield async_sessionmaker(bind=engine, expire_on_commit=False)
    finally:
        await engine.dispose()
        # Kick any lingering backends off the database or DROP would block.
        await _admin(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            f"WHERE datname = '{db_name}' AND pid <> pg_backend_pid()"
        )
        await _admin(f'DROP DATABASE IF EXISTS "{db_name}"')
