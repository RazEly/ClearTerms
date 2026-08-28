# Single-VM deployment

The default deployment is for one trusted operator using a local browser and
an unpacked Chrome extension. Docker publishes all service ports only on the
VM loopback interface, so nothing other than SSH is reachable from the
Internet.

The repository also supports a deliberately explicit public HTTP/IP mode. It
is activated only by the GitHub CD workflow; ordinary clones, `docker compose`,
`run.sh`, and a direct `deploy-vm.sh` invocation remain loopback-only.

## 1. Prepare the VM

Use an Ubuntu LTS VM with enough disk for the model, PostgreSQL, and uploads.
For GPU acceleration, install Docker Engine with the Compose V2 plugin, the
NVIDIA driver, and the NVIDIA Container Toolkit. Confirm both the host and
Docker can see the GPU:

```bash
nvidia-smi
docker run --rm --gpus all nvidia/cuda:12.4.1-base-ubuntu22.04 nvidia-smi
```

Allow key-only SSH for the administrator account. Restrict the VM firewall or
cloud security group to TCP/22 from the administrator's known IP range. For a
private deployment, do not open 5432, 8000, 9000, 9001, 11434, or 5173. Keep
the repository owned by the deploy user.

## 2. Configure and deploy

On the VM, clone the repository and deploy. The deploy script creates the
ignored `.env` with unique credentials before Compose initializes any data
volume, then preserves those values on every later deployment.

```bash
./scripts/deploy-vm.sh
```

If you need different values, update `.env` before the first deployment. Do
not change its database or MinIO passwords after their data volumes exist;
those services will still expect the original persistent credentials.

`deploy-vm.sh` defaults to GPU mode: it validates Docker's NVIDIA runtime,
validates the rendered Compose file, builds the images, runs the one-shot
`migrate` service, then waits for `GET /ready`. The web process cannot start
until the schema migration, private-bucket initialization, and Ollama model pull
have all succeeded. Re-run the same command for an update after pulling the
intended Git revision.

On a machine without an NVIDIA GPU, use CPU mode instead:

```bash
./scripts/deploy-vm.sh cpu
```

CPU mode uses the base Compose file and does not request an NVIDIA device. It
is fully functional, but document analysis will be substantially slower. GPU
mode uses the `docker-compose.gpu.yml` overlay and remains the recommended VM
configuration.

### Public HTTP/IP mode through GitHub CD

The GitHub CD workflow is the only tracked deployment path that enables public
ports. Set its existing `VM_HOST` environment secret to the VM's **stable
public IPv4 address** (not a DNS name). It passes that address to
`deploy-vm.sh --public-ip`; the values are process-scoped and are not written
to the VM's `.env`.

Before the first CD deployment, allow these inbound ports in both the cloud
security group and VM firewall:

| Port | Public purpose |
| --- | --- |
| 80 | React web application and proxied `/api` requests |

Keep 22 restricted and keep 5432, 8000, 9001, and 11434 closed publicly. A
successful CD deployment serves `http://<VM_IP>/` and creates media links under
`http://<VM_IP>/media/`. Nginx proxies those short-lived presigned URLs to the
private MinIO service over Docker's internal network; port 9000 remains closed
to the Internet.

This mode intentionally uses unencrypted HTTP, including login credentials and
bearer JWTs. Do not use it on networks where those risks are unacceptable.
It remains public after the workflow completes until the stack is stopped or a
private deployment recreates it.

The Compose file deliberately uses these loopback-only mappings:

| VM port | Purpose | Laptop tunnel needed? |
| --- | --- | --- |
| 5173 | Web app | Yes |
| 8000 | API diagnostics only | Normally no |
| 9000 | Private MinIO API | Yes |
| 9001 | MinIO console | Only for administration |
| 5432, 11434 | Database and Ollama diagnostics | Normally no |

MinIO's bucket is private. The application supplies short-lived presigned URLs
under the web app's `/media/` path, so normal attachment viewing requires only
the web-app connection. The 9000 tunnel is useful for MinIO diagnostics only.

## 3. Connect the laptop

Run this on the laptop, replacing `deploy@vm.example` with the VM SSH target:

```bash
ssh -N \
  -L 5173:127.0.0.1:5173 \
  -L 8000:127.0.0.1:8000 \
  deploy@vm.example
```

Leave that terminal running. Then open `http://localhost:5173` and log in.
For MinIO administration only, add `-L 9001:127.0.0.1:9001` and browse to
`http://localhost:9001`.

## 4. Build and load the extension

The default extension build retains the localhost web origin. With the tunnel
above, web requests, API calls, and presigned media URLs all go through
`localhost:5173`.

```bash
cd extension
npm ci
npm run build
```

In Chrome, go to `chrome://extensions`, enable **Developer mode**, choose
**Load unpacked**, and select `extension/dist`. Reload the unpacked extension
after every rebuild. Keep the SSH tunnel open before using Analyze; closing it
makes the web app and extension intentionally unavailable rather than exposing
the services publicly.

For the public CD deployment, build the unpacked extension on the computer
where Chrome runs, replacing the example with the exact `VM_HOST` IP:

```bash
cd extension
npm ci
CLEARTERMS_WEB_ORIGIN=http://203.0.113.10 npm run build
```

Load that rebuilt `extension/dist`; no SSH tunnel is needed for public mode.

## 5. Validate and operate

After deployment, from the VM verify:

```bash
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/ready
docker compose ps
```

From the laptop, verify the web app through the tunnel (or `http://<VM_IP>/` in
public CD mode) and use the extension to analyze a small Terms page. Monitor
startup or model failures with
`docker compose logs --follow migrate backend ollama ollama-pull`.

This is deliberately a single-VM design: it has no public domain, TLS
termination, high availability, managed backups, or Chrome Web Store release.
Adding any of those is a separate deployment model, not a prerequisite for this
private SSH-tunnel workflow.

## 6. Enable GitHub Actions CD

The repository includes `.github/workflows/cd.yml`. It deploys the exact
commit that passed the `CI` workflow on `main`, using SSH to update the existing
VM checkout and run `scripts/deploy-vm.sh`. A `workflow_dispatch` trigger is
also available for an intentional retry or a commit SHA that is reachable from
`main`.

Create a GitHub Actions environment named `azure-vm` and add these
**environment secrets**:

| Secret | Value |
| --- | --- |
| `VM_HOST` | The VM's stable public IPv4 address. It is used for SSH and the public HTTP/media URLs. |
| `VM_USER` | The existing SSH deploy user. |
| `VM_DEPLOY_PATH` | Absolute path to the existing repository clone on the VM, for example `/srv/clearterms`. |
| `VM_SSH_PRIVATE_KEY` | A dedicated private SSH key for Actions; put its public key in the deploy user's `~/.ssh/authorized_keys` on the VM. |
| `VM_SSH_KNOWN_HOSTS` | The VM host key line, generated from a trusted connection with `ssh-keyscan -H <vm-host>`. Verify its fingerprint out of band before storing it. |
| `VM_RUNTIME` | Optional: `gpu` (default) or `cpu`. |
| `CLEARTERMS_OPENROUTER_API_KEY` | Required Environment secret. A non-empty key makes OpenRouter the primary provider. |
| `CLEARTERMS_AGENT_MODEL` | Required Environment variable or secret: the OpenRouter model slug. |
| `CLEARTERMS_MODEL_VERSION` | Required Environment variable or secret: a new cache version matching that model. |

The CD workflow writes these three OpenRouter values into the VM's owner-only
root `.env` before Compose starts. The API key is then passed only to the
backend and migration containers. Compose also starts and pulls the configured
local Ollama fallback model. Every analysis tries OpenRouter first; if any
primary request fails, the backend retries the entire document with Ollama and
stores that result under a separate fallback cache version. A cached fallback
never suppresses a future OpenRouter-first attempt.

Use a dedicated key without a passphrase because GitHub Actions has no
interactive prompt. Restrict it in `authorized_keys` where practical (for
example, to GitHub-hosted runner address ranges only if your network policy can
maintain that list). Keep the VM clone owned by `VM_USER`, retain its ignored
`.env`, and do not make tracked edits directly in that clone: CD intentionally
refuses to overwrite tracked local changes. Its `origin` remote must also be
fetchable by `VM_USER`; for a private repository, give that user a separate
read-only GitHub deploy key or another non-interactive read credential.

The workflow uses strict host-key verification; it never trusts a key obtained
during the deploy. Add environment protection rules in GitHub if you want an
approval before production deploys.
