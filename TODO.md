# Production-readiness backlog

Assessment: ClearTerms is a solid MVP/internal beta, but is not ready for a
public launch. Priorities below are ordered by launch risk. Items marked DONE
remain as context for controls already implemented.

## P0 — public-launch blockers (security and privacy)

1. [DONE] **Make storage and attachments private.**
   - The Compose bucket policy is private and MinIO is loopback-only. The API
     returns short-lived presigned URLs only after attachment authorization;
     direct-message participants, post readers, and upload owners are checked.
   - Security regressions cover cross-user upload theft and attachment/message
     enumeration. A future public deployment still needs HTTPS S3 URLs.

2. **Put the public app behind TLS and isolate internal services.**
   - Compose binds PostgreSQL (`5432`), MinIO API/console (`9000`/`9001`),
     Ollama (`11434`), the backend (`8000`), and the web app (`5173`) to VM
     loopback for the private SSH-tunnel workflow. Only the HTTPS edge should
     be public if this becomes a public service.
   - Deploy a reverse proxy/load balancer with managed certificates, HTTP→HTTPS
     redirect, secure headers, and appropriate request limits. Use HTTPS for
     public S3 URLs too.
   - Keep operational services on the internal Docker network (or localhost
     only when needed for administration) and firewall them at the
     infrastructure layer.

3. **Finish abuse prevention.**
   - [DONE] Application limits now cover signup, uploads, forum writes, votes,
     direct messages, preferences, and read-state writes; attachments have
     per-user byte/count quotas and the upload path streams to temporary storage
     with an enforced byte cap.
   - Add edge-level limits after the public TLS/proxy boundary exists, plus
     signup anti-automation and email verification.

4. **Make session credentials resistant to theft and revocable.**
   - The web JWT is in `localStorage` and is copied into extension storage;
     XSS can exfiltrate it. Logout only clears the client copy.
   - Move the web session to secure, httpOnly, SameSite cookies or use
     short-lived access tokens plus a protected refresh flow. Implement token
     rotation/revocation and forced logout after credential compromise.

5. **Make the Chrome extension deployable.**
   - The extension and its manifest are hard-coded to localhost HTTP origins.
   - Introduce build-time environment configuration that generates both the JS
     config and manifest from one source of truth. Add a signed packaged build,
     Chrome Web Store release process, and production end-to-end tests.

6. **Decide and enforce analysis privacy.**
   - Analyses are intentionally a shared global cache: any authenticated user
     who guesses a document ID can read its URL and findings.
   - Confirm this is acceptable in the privacy model. If not, scope detail
     access to a user's history/authorization while retaining an internal
     deduplicated cache, and make externally visible IDs non-enumerable.

7. **Complete input-origin protections.**
   - Add explicit CORS allowlists and `TrustedHostMiddleware` for the deployed
     domains. Trust `X-Forwarded-*` only from the TLS proxy that strips
     caller-supplied headers.
   - Update the IP rate-limit dependency to use the validated forwarded client
     address; otherwise all proxied users share one login bucket.

8. [DONE] **Reject unsafe production JWT secrets.**
   - Non-dev startup refuses the application default secret and any secret
     under 32 bytes. Compose supplies a committed 32-byte local default for
     zero-setup private use; replace it before any public deployment.

9. [DONE] **Introduce initial rate limiting.**
   - The `rate_limits` table supplies fixed-window limits for login, signup,
     analysis, uploads, forum writes, direct messages, preferences, and
     acknowledgement writes. P0 item 3 retains the edge-level controls.

10. [DONE] **Emit structured logs.**
    - JSON logging is installed for application and Uvicorn loggers. P1 still
      requires correlation IDs, access telemetry, metrics, and alerting.

## P1 — high (reliability, operations, and correctness)

1. **Use durable background jobs.**
   - The analysis queue is in-process, so queue depth, fairness, and worker
     limits break across replicas or restarts.
   - Attachment transforms run as FastAPI `BackgroundTasks`; a restart can
     leave rows permanently pending/failed with no retry.
   - Move analysis and media work to a durable broker/worker system with job
     persistence, retries, idempotency, dead-letter handling, and status
     visibility. Schedule the existing orphan-attachment sweep.

2. [DONE] **Separate database migrations from web startup.**
   - The one-shot Compose `migrate` service uses the same backend image and the
     API waits for it to complete successfully before starting.

3. [DONE] **Implement liveness and readiness correctly.**
   - `/health` is process liveness; `/ready` checks database connectivity plus
     object storage and the configured model provider in parallel with bounded
     timeouts. Dependency outages no longer block liveness startup.

4. **Establish secrets, backup, and disaster-recovery controls.**
   - Use a managed secret store, least-privilege database/S3 credentials, and
     rotation. Do not rely on development defaults outside Compose.
   - Define encrypted database and object-storage backups, retention, restore
     tests, recovery objectives, and an incident runbook.

5. **Set runtime and deployment guardrails.**
   - Add CPU/memory/PID limits, autoscaling policy, model capacity planning,
     graceful shutdown timeouts, and database connection limits.
   - Pin and regularly update base images/dependencies; generate an SBOM and
     scan images and dependencies for vulnerabilities.

6. **Add production observability.**
   - Add request/correlation IDs, access logs, metrics (latency, error rate,
     queue depth, job duration, model failures), tracing, centralized error
     reporting, dashboards, alerts, and defined SLOs.

7. **Harden media processing.**
   - Run transforms in constrained workers, preserve retry/error diagnostics,
     and add malware/content scanning as appropriate. Verify deletion handles
     storage failures and does not leave private orphaned objects.

8. **Add public-service policy features.**
   - Before exposing forum/DM/media features, add moderation/reporting,
     abuse handling, account deletion/export, data-retention controls, privacy
     policy, terms of service, and support/incident processes.

## P2 — quality, testing, and maintainability

1. **Cover the frontend and extension with tests.**
   - There are no frontend component/browser tests and no extension behavior
     tests. Add unit/component coverage plus authenticated browser E2E tests
     for core web and extension flows, uploads, failures, and deep links.

2. **Make CI match the release surface.**
   - [DONE] CI typechecks and builds the extension, validates both CPU/GPU
     Compose renderings, and builds backend/frontend images.
   - Add staging smoke tests, migration execution, security/secrets/dependency
     and image scanning, coverage reporting, packaging for release, and a
     controlled deployment/promotion pipeline.

3. **Introduce LLM quality and safety gates.**
   - Create a versioned, hand-labelled representative TOS evaluation set with
     accuracy/regression thresholds. Run it before model/prompt release.
   - Test adversarial/prompt-injection inputs, timeout/fallback behavior, and
     cost/latency budgets. Do not make legal-language claims beyond measured
     model performance.

4. **Resolve documentation drift.**
   - Keep README, CLAUDE, nginx comments, and deployment instructions aligned
     with the queue, logging, CI, and extension behavior as the release process
     evolves.

5. **Optimize the frontend delivery path.**
   - The production build reports a >500 KB JavaScript chunk. Add route-level
     code splitting and performance budgets, then measure Core Web Vitals in
     staging/production.

## Validation snapshot (2026-08-18)

- Passed: backend Ruff and mypy; frontend lint/build; extension typecheck/build;
  and `docker compose config --quiet` with injected test-only values.
- Full backend test run: 65 passed, 1 skipped, and 157 database-backed tests
  could not start because this assessment sandbox cannot access the Docker
  socket. Those errors were environmental, not failing application assertions.
