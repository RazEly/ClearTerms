"""Shared pytest fixtures.

Run from backend/ so the editable install resolves `app`:

    uv run --project backend pytest

Tests run against a real PostgreSQL database in a throwaway container
(testcontainers), matching production — no SQLite, so dialect differences (FK
enforcement, type semantics) can't hide until runtime. One container is started
per test session; the schema is built once from the ORM metadata. Per-test
isolation comes from wrapping every test in an outer transaction that is always
rolled back, so tests never see each other's rows and the schema is never rebuilt.

The `session` fixture yields a session bound to that transaction; the `client`
fixture overrides `app.db.engine.get_session` to hand every request that same
session, so writes a request flushes stay visible to later requests in the test
without needing a commit (the app's repos flush; get_session owns the commit).

`client` also owns an analysis-queue lifecycle — start on entry, stop on exit —
because httpx.ASGITransport does not run FastAPI's lifespan, which is what
starts the queue in production. That makes it a per-test resource for the ~100
tests that take the fixture, not just the ones about analysis: a test that
leaks a worker task leaks it into a database engine disposed moments later,
which is why the teardown is in a `finally`.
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


def pytest_sessionstart(session: pytest.Session) -> None:
    """Ensure real-agent tests have their local model before collection.

    Prefer an already-running host Ollama, which is what CI sets up and caches.
    On a normal developer machine, start just the project's pinned Ollama
    Compose service and point the test settings at its dynamic loopback port.
    This happens before ``tests/system/test_agent.py`` is imported, so no test
    tier is silently omitted during collection.
    """
    del session  # pytest hook signature; session state is not needed here.
    if _ollama_has_model_at(settings.ollama_base_url, LIGHT_MODEL):
        return
    if not shutil.which("docker"):
        raise pytest.UsageError(
            "Full pytest requires Docker or a reachable Ollama with "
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
        _test_compose("up", "--detach", "ollama")
        _test_compose("run", "--rm", "ollama-pull")
        endpoint = _test_compose("port", "ollama", "11434")
    except subprocess.CalledProcessError as error:
        detail = error.stderr.strip() or error.stdout.strip()
        raise pytest.UsageError(f"Could not provision test Ollama: {detail}") from error

    settings.ollama_base_url = f"http://{endpoint}"
    classifier.build_agent.cache_clear()
    classifier.build_ollama_fallback_agent.cache_clear()


def pytest_sessionfinish(session: pytest.Session, exitstatus: int) -> None:
    """Remove the Compose-owned test Ollama container and its model volume."""
    del session, exitstatus
    if _test_ollama_environment is None:
        return
    try:
        _test_compose("down", "--volumes", "--remove-orphans")
    except subprocess.CalledProcessError:
        # Preserve the test result; the unique project name is fixed and the
        # next run's `up` can recover any container Docker left behind.
        pass


@pytest.fixture(autouse=True)
def light_agent() -> Iterator[None]:
    """Point the agent at a small, fast model for every test tier.

    The slow tier still makes real model calls, but uses the same known local
    test model so plain ``uv run pytest`` does not depend on a developer's
    optional OpenRouter configuration. ``build_agent`` is ``lru_cache``d and
    reads the model name once, so the cache is cleared around the override.
    """
    original_model = settings.agent_model
    original_version = settings.model_version
    settings.agent_model = LIGHT_MODEL
    settings.model_version = f"test-{LIGHT_MODEL}"
    classifier.build_agent.cache_clear()
    classifier.build_ollama_fallback_agent.cache_clear()
    try:
        yield
    finally:
        settings.agent_model = original_model
        settings.model_version = original_version
        classifier.build_agent.cache_clear()
        classifier.build_ollama_fallback_agent.cache_clear()


@functools.cache
def ollama_has_model(model: str) -> bool:
    """True if Ollama is up and ``model`` is pulled. Cached per model name.

    Shared by the integration analysis tests (which drive the light model
    end to end) and the system tier. ``pytest_sessionstart`` provisions the
    model through Docker when a host Ollama is unavailable, so the full suite
    does not silently omit either tier.
    """
    return _ollama_has_model_at(settings.ollama_base_url, model)


@pytest.fixture(autouse=True)
def _skip_without_ollama(request: pytest.FixtureRequest) -> None:
    """Require the light Ollama model for every ``needs_ollama`` test.

    Marked tests exercise the real agent through the light model; unmarked
    tests (the bulk of the suite) never touch Ollama, so this is a no-op for
    them. The reachability probe is cached, so a marked-heavy run pays for it
    once. The system tier does the same module-level check against LIGHT_MODEL.
    A full suite must not silently omit real-agent coverage, so a missing
    dependency is a failure rather than a skip.
    """
    if request.node.get_closest_marker("needs_ollama") and not ollama_has_model(
        LIGHT_MODEL
    ):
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
    session: AsyncSession,
    db_connection: AsyncConnection,
    monkeypatch: pytest.MonkeyPatch,
) -> AsyncIterator[httpx.AsyncClient]:
    from app.db.engine import get_session
    from app.main import app
    from app.services.queue import queue

    async def _override_get_session() -> AsyncIterator[AsyncSession]:
        yield session

    app.dependency_overrides[get_session] = _override_get_session
    # Bind the global SessionFactory to the per-test connection too. Overriding
    # get_session only reroutes *request* sessions; a fire-after-response
    # BackgroundTask (attachment processing) opens its own session straight from
    # SessionFactory, which otherwise points at the real localhost:5432 — present
    # on a dev box, absent in CI's testcontainer (random port). Savepoint mode so
    # the bg task's commits land on the shared connection and roll back at teardown.
    monkeypatch.setattr(
        engine_module,
        "SessionFactory",
        async_sessionmaker(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ),
    )
    # Shared-connection caveat, specific to this fixture: StaticPool hands every
    # checkout the same DBAPI connection, so a queue worker's session and the
    # request session here emit BEGIN/COMMIT/ROLLBACK on ONE connection. A job
    # that rolls back — get_or_create_document does exactly that to recover from
    # a lost insert race — therefore rolls back this test's request session too,
    # discarding e.g. the user auth_headers created. Production never shares a
    # connection this way. It is why the get-or-create race is tested at the
    # service layer on file_session_factory (see
    # test_concurrent_jobs_for_the_same_text_share_one_document) rather than by
    # driving two concurrent identical-hash requests through this client.
    # httpx.ASGITransport does not run FastAPI's lifespan, so nothing else
    # starts the queue for these tests. The worker opens its own session, so it
    # binds to the same per-test db_connection (savepoint mode) as `session`: a
    # worker's committed writes land on a shared savepoint the test can see, and
    # the outer-transaction rollback at teardown still discards everything.
    worker_factory = async_sessionmaker(
        bind=db_connection,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    await queue.start(worker_factory, workers=1)
    try:
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
            yield c
    finally:
        # try/finally, not a bare sequence: pytest throws a failing test's
        # exception into this generator at the `yield` above, so without this
        # both cleanup steps would be skipped — leaking a worker task whose
        # session factory is torn down moments later.
        await queue.stop()
        app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def committing_client(
    db_connection: AsyncConnection, monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    """A client whose requests each get a fresh session from the real get_session.

    The `client` fixture above cannot test the request transaction boundary: it
    overrides get_session to hand every request one long-lived session, so a
    flush in request A is visible to request B whether or not anything ever
    commits. This fixture deliberately leaves get_session alone and gives each
    request its own session, so data only crosses a request boundary if
    get_session actually commits.

    Every session binds to the one per-test ``db_connection`` (via the patched
    SessionFactory), so a real commit in request A lands on a savepoint the whole
    connection shares and is visible to request B — while the outer transaction's
    rollback at teardown still discards it all. get_session resolves
    SessionFactory as a module global on each call, so patching the attribute is
    enough.
    """
    monkeypatch.setattr(
        engine_module,
        "SessionFactory",
        async_sessionmaker(
            bind=db_connection,
            expire_on_commit=False,
            join_transaction_mode="create_savepoint",
        ),
    )

    # No dependency_overrides entry: the real, committing get_session is the
    # thing under test. Assert it, so a leaked override from another fixture
    # cannot silently turn this back into the shared-session setup.
    assert engine_module.get_session not in app.dependency_overrides

    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c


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
