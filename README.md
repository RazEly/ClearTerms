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

### Dependencies

All platforms need Git and enough Docker disk space and memory for the Ollama
model.

- **Docker Compose path:** Docker Engine plus the Compose V2 plugin on Linux,
  or Docker Desktop on macOS and Windows. Windows must use Linux containers;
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

### Operating a production VM

GitHub CD is the normal way to deploy a new, CI-tested revision. You can also
operate the existing VM directly after a reboot or planned shutdown; this does
not require a new CD run. Docker services use `restart: unless-stopped`, so
first check whether they resumed automatically:

```bash
cd <the VM_DEPLOY_PATH configured for CD>
docker compose ps
```

If the stack is not running, start the already-deployed revision with the
deployment script. Use the VM's stable public IPv4 address and its configured
runtime (`cpu` below; use `gpu` only on a VM with the NVIDIA Docker runtime):

```bash
./scripts/deploy-vm.sh cpu --public-ip <VM_PUBLIC_IP>
```

This command is safe to repeat: it preserves the data volumes, reconciles
deployment credentials, applies migrations, and waits for the backend to be
ready. Do not use bare `docker compose up` for the production VM: it does not
apply the CD public-IP settings and can use local defaults if `.env` is absent.
Do not edit tracked files or delete the VM checkout or its ignored `.env`; CD
intentionally refuses tracked changes, and `.env` contains the credentials for
the persistent services. Keep a secure backup of that file.

### Installation

1. Install Git, Docker and Compose V2.
2. Clone the repository and enter it:

   ```bash
   git clone https://github.com/razilai/ClearTerms.git
   cd ClearTerms
   docker compose up --detach --build
   ```

For an NVIDIA-enabled Linux machine with Docker's NVIDIA runtime, start with
the GPU overlay:

```bash
docker compose -f docker-compose.yml -f docker-compose.gpu.yml up --detach --build
```

### Load the Chrome extension

No build is required after cloning the repository: the two unpacked extension
artifacts are tracked in Git.

1. Open `chrome://extensions`, enable **Developer mode**, and choose **Load unpacked**.
2. Choose one artifact:
   - `extension/dist-vm` for the public VM at `http://20.120.20.113`; or
   - `extension/dist-local` for the local app at `http://localhost:5173`.
3. Sign in using that extension's toolbar icon.

These are deliberately separate extensions. They do not automatically fail over
between the VM and localhost, so analyses always use the environment you chose.
Disable the other one if it was previously loaded to avoid duplicate icons. See
[`extension/README.md`](extension/README.md) for SSH-tunnel guidance and
maintainer rebuild instructions.

## How to run the tests

From the project root:

```bash
# Complete suite:
cd backend
uv sync
uv run pytest

# Skipping model loading & stress tests:
uv run pytest --fast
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
├── backend/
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
