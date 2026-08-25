#!/usr/bin/env bash
# Start ClearTerms. On a fresh machine run ./setup.sh first — it installs the
# prerequisites, writes .env and seeds. This script is the everyday driver.
#
# Three modes:
#   ./run.sh dev      infra in docker, backend + frontend on the host with hot
#                     reload. Ollama runs on the host. Fast iteration. (default)
#   ./run.sh docker   everything in containers (db, minio, ollama, backend,
#                     frontend) via docker compose. Prod-like, no host deps.
#   ./run.sh seed     fill an already-running stack with demo users, forum
#                     threads, DMs and images. Waits for the backend to answer
#                     first. Extra args go to scripts/seed.py (--days,
#                     --no-backdate, --help, …). Safe to re-run.
#
# The agent runs on qwen2.5:0.5b (backend default in app/core/config.py); the
# ollama serve/pull below bring it up on the host for dev mode.
set -e
cd "$(dirname "$0")"

# Shared .env handling and the backend health wait live here — setup.sh needs
# the same helpers, and the sed that rewrites .env is not worth writing twice.
. scripts/lib-common.sh

mode="${1:-dev}"

case "$mode" in
docker)
    # No secret gate here: docker-compose.yml carries defaults for every value,
    # so the stack starts without a .env. setup.sh still generates real ones,
    # and dev mode below writes its own.

    # Free ports first: dev mode leaves db/minio containers running detached, and
    # they bind the same ports the full graph wants (5432, 9000/9001). Tear them
    # down so the up below doesn't hit "address already in use".
    docker compose down
    # NOTE: a host Ollama on :11434 (from dev mode or the app) still clashes with
    # the ollama container. Stop it manually if you hit a bind error on 11434.

    # Whole graph in containers; --build picks up code changes. Ctrl-C stops all.
    exec docker compose up --build
    ;;

seed)
    # --help and --preview-images never talk to the backend; don't make them sit
    # through the health wait.
    for arg in "${@:2}"; do
        case "$arg" in
        -h | --help | --preview-images)
            exec uv run --project backend python scripts/seed.py "${@:2}"
            ;;
        esac
    done

    # Backdating rewrites created_at over a direct Postgres connection, so the
    # seeder needs the same POSTGRES_PASSWORD compose does. --no-backdate skips
    # that pass entirely, and then only the HTTP API is touched.
    if [[ " ${*:2} " != *" --no-backdate "* ]]; then
        check_compose_secrets
    fi

    # Works against either mode: both publish the backend on :8000.
    if ! wait_for_backend 120; then
        printf 'Start the stack first: ./run.sh docker (or ./run.sh dev).\n' >&2
        exit 1
    fi

    # uv run syncs backend/ on the way in, so no separate install step. Extra
    # args pass through: ./run.sh seed --days 40 --no-backdate
    exec uv run --project backend python scripts/seed.py "${@:2}"
    ;;

dev)
    ensure_compose_secrets "development-only"

    trap 'kill 0' EXIT

    # The LLM backend is chosen in backend/.env (CLEARTERMS_LLM_PROVIDER). With
    # "openrouter" the host Ollama is unused and agent_model/model_version come
    # from backend/.env (an OpenRouter slug), so the ollama serve/pull below is
    # skipped.
    provider="$(sed -n 's/^CLEARTERMS_LLM_PROVIDER=//p' backend/.env 2>/dev/null | tail -1)"
    provider="${provider:-ollama}"

    # Ensure Postgres + MinIO are up (idempotent; skips if already healthy).
    docker compose up -d db minio

    # Create the bucket if it doesn't exist yet.
    docker compose run --rm createbucket

    # Apply any pending migrations.
    (cd backend && uv run alembic upgrade head)

    if [ "$provider" = ollama ]; then
        # Start Ollama only if it isn't already serving on :11434.
        if ! curl -sf -m 2 http://localhost:11434/api/tags >/dev/null 2>&1; then
            ollama serve &
            until curl -sf -m 2 http://localhost:11434/api/tags >/dev/null 2>&1; do
                sleep 0.5
            done
        fi

        # Pull the model on the host Ollama (no-op if already present). Must
        # match the backend default agent_model in app/core/config.py.
        ollama pull "qwen2.5:0.5b"
    fi

    (cd backend && uv run uvicorn app.main:app --reload) &
    (cd frontend && npm run dev) &

    wait
    ;;

*)
    echo "usage: $0 [dev|docker|seed]" >&2
    exit 2
    ;;
esac
