# ClearTerms

## Project overview

ClearTerms is a web application and Chrome extension that help people understand
terms-of-service documents. The extension can detect and extract terms from the
current page; the web app lets users submit terms directly, review past analyses,
manage the clause categories they care about, and participate in the forum and
messages features.

The backend analyses each document once, caches the category-level results by a
hash of its normalized text, and then calculates a personal verdict from each
user's preferences. Changing a preference therefore updates existing verdicts
without rerunning the model.

The stack comprises:

- **Frontend:** React, TypeScript, Vite, and Mantine.
- **Backend:** FastAPI, SQLAlchemy, Alembic, and PostgreSQL.
- **AI analysis:** OpenRouter when configured, with local Ollama as automatic
  failover (Ollama is the local-only default).
- **Supporting services:** MinIO for attachments and PostgreSQL for data.
- **Extension:** a Chrome Manifest V3 extension built with TypeScript and
  esbuild.

## How to run

### Choose a run method

Docker Compose is the recommended, cross-platform option. It starts PostgreSQL,
MinIO, Ollama, the backend, frontend, and a one-shot cold seed in containers.
On a fresh local volume the seed creates demo users, forum activity, messages,
and images before the frontend starts. `run.sh` is a Bash helper for local
development: it can start the same containerized stack, or run the backend and
frontend on the host with hot reload.

| Option | Best for | Command |
| --- | --- | --- |
| Docker Compose | Linux, macOS, Windows, or a production-like local stack | `docker compose up --detach --build` |
| `run.sh docker` | A foreground containerized stack from a Bash shell | `./run.sh docker` |
| `run.sh dev` | Linux/macOS (or WSL) hot-reload development | `./run.sh dev` |
| `run.sh seed` | Adding or refreshing demo data in a running stack | `./run.sh seed` |

The first start downloads the Ollama model, builds the local images, and applies
the cold seed, so allow several minutes. The app is available at
<http://localhost:5173> once initialization completes. The API is available at
<http://localhost:8000>. Stop/restart cycles preserve the seed marker and do
not replay demo data; `docker compose down --volumes` creates a fresh cold-seed
environment.

### Dependencies

All platforms need Git and enough Docker disk space and memory for the Ollama
model.

- **Docker Compose path:** Docker Engine plus the Compose V2 plugin on Linux,
  or Docker Desktop on macOS and Windows. Windows must use Linux containers;
  the WSL 2 backend is recommended.
- **`run.sh dev` path:** Bash, Docker Compose, [uv](https://docs.astral.sh/uv/),
  Node.js 22+, npm, and Ollama installed on the host. It runs PostgreSQL and
  MinIO in Docker, but runs the API, Vite dev server, and Ollama on the host.
- **Tests:** Docker is required because the backend test suite starts a
  throwaway PostgreSQL container. `uv` is required for backend tests; Node.js
  22+ and npm are required for frontend and extension checks.

A fresh local clone can start with Docker Compose alone. Its credentials and
ports are intentional local-only defaults: all published services bind to
`127.0.0.1`, so no HTTP service is exposed on the machine's network address.

```bash
docker compose up --detach --build
```

For a VM/CD deployment, use `scripts/deploy-vm.sh` instead. It generates
unique ignored `.env` credentials before PostgreSQL and MinIO create persistent
volumes. Do not take a local default data volume and expose it publicly.

### Linux

1. Install Git, Docker Engine, and the Compose V2 plugin. Ensure your user can
   run `docker` without `sudo`.
2. Clone the repository and enter it:

   ```bash
   git clone https://github.com/razilai/ClearTerms.git
   cd ClearTerms
   ```

3. Start with either approach:

   ```bash
   # Start all services (loopback-only local defaults)
   docker compose up --detach --build

   # Or: one-time dependency/secrets setup, build, start, and seed demo data
   ./setup.sh

   # Later foreground containerized runs
   ./run.sh docker

   # Or: host backend + Vite hot reload, Docker data services
   ./run.sh dev
   ```

`setup.sh` can install missing Docker and `uv` on apt-based Linux systems after
confirmation. It is intended for a first machine setup, not ordinary restarts.

### macOS

1. Install Git and Docker Desktop, then start Docker Desktop.
2. Clone the repository and use either Docker Compose or the Bash helper:

   ```bash
   git clone https://github.com/razilai/ClearTerms.git
   cd ClearTerms

   docker compose up --detach --build
   # or, for first-time setup and demo data:
   ./setup.sh
   ```

Apple Silicon is supported through the default CPU stack. `./run.sh dev` also
works when its host-development dependencies are installed. GPU mode is not
available on macOS.

### Windows

1. Install Git and Docker Desktop. Configure Docker Desktop to use Linux
   containers and the WSL 2 backend.
2. Clone the repository in a WSL distribution (recommended), then run:

   ```bash
   git clone https://github.com/razilai/ClearTerms.git
   cd ClearTerms
   docker compose up --detach --build
   ```

   In PowerShell, run `docker compose up --detach --build` from the cloned
   repository.

`run.sh`, `setup.sh`, and the shell scripts under `scripts/` require Bash. Use
them from WSL or Git Bash, rather than Command Prompt or PowerShell.
### Manage the Docker stack

```bash
# Confirm that dependencies, storage, and the model are ready
curl --fail http://localhost:8000/ready

# Follow service logs
docker compose logs --follow

# Stop containers while retaining volumes and data
docker compose stop

# Stop and remove containers and networks (named volumes remain)
docker compose down
```

In PowerShell, check readiness with:

```powershell
Invoke-WebRequest http://localhost:8000/ready | Select-Object -Expand StatusCode
```

For an NVIDIA-enabled Linux machine with Docker's NVIDIA runtime, start with
the GPU overlay:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --detach --build
```

### Build and load the Chrome extension

With the app running on the same machine:

```bash
cd extension
npm ci
npm run build
```

Open `chrome://extensions`, enable **Developer mode**, choose **Load unpacked**,
and select `extension/dist`. Rebuild and reload the extension after source
changes. The extension uses the web app's login session, so sign in to the web
app before analysing a page.

For private VM use, including SSH tunnels and GPU deployment, see
[the VM deployment guide](docs/vm-deployment.md).

## How to run the tests

`uv run pytest` runs every backend test tier: unit, integration, security,
stress, and System. System includes real-model checks plus an isolated Docker
Compose E2E test. It never silently skips a tier. Docker is required: tests use
a temporary PostgreSQL container, and real-agent tests start the project's
pinned Ollama Compose service when a suitable host Ollama is not already
running. The Compose System test starts a separate stack with dynamic loopback
ports and exercises the frontend proxy, authentication, analysis queue, Ollama,
and PostgreSQL.

```bash
# Backend: the complete suite (about two minutes on this machine)
cd backend
uv sync
uv run pytest

# Backend: local feedback without Ollama, Compose E2E, or load tests
uv run pytest --fast
```

Run the frontend and extension quality checks separately:

```bash
cd frontend
npm ci
npm run lint
npm run build

cd ../extension
npm ci
npm run typecheck
npm run build
```

To increase the request flood in the complete suite for a soak run, set
`CLEARTERMS_STRESS_REQUESTS` before the standard command:

```bash
cd backend
CLEARTERMS_STRESS_REQUESTS=1000000 uv run pytest
```

## File structure

This is an short overview of the main components of the backend, not a comprehensive file listing.

```text
ClearTerms/
├── backeend/
│   ├── app/
│   │   ├── api/                     HTTP routes
│   │   ├── agent/                   LLM classification, chunking, prompts
│   │   ├── core/                    Config, logging, and object storage
│   │   ├── db/                      Database engine
│   │   ├── models/                  ORM entities
│   │   ├── schemas/                 Pydantic API contracts
│   │   ├── services/                Logic and analysis queue
│   │   └── main.py
│   ├── alembic/                     PostgreSQL schema migrations
├── frontend/                        React web application
├── extension/                       Chrome extension
├── tests/                           Backend test suites
│   ├── unit/                        Isolated business-logic and utility tests
│   ├── integration/                 API, persistence, and service integration tests
│   ├── security/                    Authentication, authorization, and hostile-input tests
│   ├── system/                      Cross-component, real-agent, and Compose E2E checks
│   ├── stress/                      Concurrency and load tests
```

## Folder responsibilities

The backend follows a deliberate dependency direction:

```text
api  →  services  →  db / agent
core is shared infrastructure and does not depend on those layers.
```

- `backend/app/api/` translates HTTP requests into service calls; it should not
  contain business rules or query the database directly.
- `backend/app/services/` owns application workflows such as authentication,
  document analysis, forum activity, messages, notifications, preferences, and
  rate limiting.
- `backend/app/db/` owns persistence mechanics and repository queries;
  `models/` defines database tables, while `schemas/` defines the public API
  shapes independently of the database.
- `backend/app/agent/` is the model-facing boundary. It owns prompts,
  classification, parsing, evidence, and text chunking, but is unaware of user
  preferences and database caching.
- `backend/app/core/` contains cross-cutting infrastructure shared by the
  application, including settings, logging, and MinIO storage support.
- `backend/alembic/` records ordered database schema changes. Apply them with
  `alembic upgrade head` (handled automatically by Compose).
- `frontend/src/` implements the browser experience; route screens belong in
  `pages/`, reusable display pieces in `components/`, and API/auth state in
  their respective folders.
- `extension/src/` implements the deliberately thin browser extension: it
  detects and extracts terms, relays the web-app token, and sends analysis
  requests through its background worker.
- `tests/` is split by intent so quick everyday checks, cross-component checks,
  security coverage, and expensive stress scenarios can run independently.
- `scripts/` contains operational automation, including reproducible seeding
  and private-VM deployment/backup helpers; `docs/` contains the corresponding
  guidance and design records.
