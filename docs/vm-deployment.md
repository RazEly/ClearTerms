# Private single-VM deployment

This deployment is for one trusted operator using a local browser and an
unpacked Chrome extension. The VM runs every container. By default, Docker
publishes all service ports only on the VM loopback interface, so nothing other
than SSH needs to be reachable from the Internet. An opt-in direct-IP mode can
expose only the web app and presigned-media endpoint.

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
cloud security group to TCP/22 from the administrator's known IP range. Keep
the repository owned by the deploy user.

## 2. Configure and deploy

On the VM, clone the repository and deploy. No `.env` setup is required: the
Compose stack has committed high-entropy defaults so a private VM can start
immediately.

```bash
./scripts/deploy-vm.sh
```

If you later need different values, copy `.env.example` to `.env` and set the
relevant overrides. The defaults are public to anyone with the repository, so
replace them before exposing any service beyond this private SSH-only setup.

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

### Optional: direct access by VM IP

The default remains private. To access the app without an SSH tunnel, assign
the VM a stable public IP and add these values to its root `.env`, replacing the
placeholder with that address:

```dotenv
CLEARTERMS_WEB_BIND_ADDRESS=0.0.0.0
CLEARTERMS_MEDIA_BIND_ADDRESS=0.0.0.0
CLEARTERMS_WEB_ORIGIN=http://<VM_PUBLIC_IP>:5173
CLEARTERMS_S3_PUBLIC_ENDPOINT_URL=http://<VM_PUBLIC_IP>:9000
```

Then re-run `./scripts/deploy-vm.sh`. Allow TCP/5173 and TCP/9000 only from the
trusted operator's public IP in both the cloud security group and VM firewall.
Do **not** expose 5432, 8000, 9001, or 11434. The frontend proxies API calls,
so 8000 remains private; 9000 is required only because browsers fetch private
attachments from MinIO with short-lived presigned URLs.

This IP-based option is plain HTTP. It is suitable only for tightly
source-restricted, short-lived operator access; login tokens and requests are
not encrypted in transit. For access over an untrusted network, use a domain
and TLS reverse proxy instead of this mode.

The Compose file deliberately uses these loopback-only mappings:

| VM port | Purpose | Laptop tunnel needed by default? |
| --- | --- | --- |
| 5173 | Web app | Yes |
| 8000 | Backend API (the frontend proxies it) | Optional, for diagnostics |
| 9000 | Private MinIO presigned media URLs | Yes |
| 9001 | MinIO console | Only for administration |
| 5432, 11434 | Database and Ollama diagnostics | Normally no |

MinIO's bucket is private. The application supplies short-lived presigned URLs;
the 9000 tunnel is necessary while an attachment URL is being viewed.

## 3. Connect the laptop

Run this on the laptop, replacing `deploy@vm.example` with the VM SSH target:

```bash
ssh -N \
  -L 5173:127.0.0.1:5173 \
  -L 9000:127.0.0.1:9000 \
  deploy@vm.example
```

Leave that terminal running. Then open `http://localhost:5173` and log in.
For MinIO administration only, add `-L 9001:127.0.0.1:9001` and browse to
`http://localhost:9001`.

## 4. Build and load the extension

The extension defaults to the same localhost web origin. With the tunnel above,
`localhost:5173` and presigned media URLs refer to the VM without changing
extension source or its manifest.

```bash
cd extension
npm ci
npm run build
```

For direct-IP mode, build the extension with the same web origin configured on
the VM. This writes the origin into both the JavaScript bundle and generated
manifest, so Chrome grants exactly that host permission:

```bash
cd extension
npm ci
CLEARTERMS_WEB_ORIGIN=http://<VM_PUBLIC_IP>:5173 npm run build
```

In Chrome, go to `chrome://extensions`, enable **Developer mode**, choose
**Load unpacked**, and select `extension/dist`. Reload the unpacked extension
after every rebuild. In the default private mode, keep the SSH tunnel open
before using Analyze.

## 5. Validate and operate

After deployment, from the VM verify:

```bash
curl --fail http://127.0.0.1:8000/health
curl --fail http://127.0.0.1:8000/ready
docker compose ps
```

From the laptop, verify the web app through the tunnel and use the extension to
analyze a small Terms page. Monitor startup or model failures with
`docker compose logs --follow migrate backend ollama ollama-pull`.

Create a backup before upgrades and schedule one from the deploy user's crontab
if the data matters:

```bash
./scripts/backup-vm.sh
# Example: 30 2 * * * cd /srv/clearterms && ./scripts/backup-vm.sh >> /var/log/clearterms-backup.log 2>&1
```

The script writes timestamped PostgreSQL custom dumps and MinIO archives under
`backups/` by default (or `$CLEARTERMS_BACKUP_DIR`) with SHA-256 checksums. It
briefly stops MinIO to make the object archive consistent. Copy these backups
off the VM and test restoration on a non-production copy: restore the database
with `pg_restore` into PostgreSQL, then replace the MinIO `/data` volume with
the contents of `minio-data.tar.gz` while MinIO is stopped.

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
| `VM_HOST` | The VM's DNS name or public IP address. |
| `VM_USER` | The existing SSH deploy user. |
| `VM_DEPLOY_PATH` | Absolute path to the existing repository clone on the VM, for example `/srv/clearterms`. |
| `VM_SSH_PRIVATE_KEY` | A dedicated private SSH key for Actions; put its public key in the deploy user's `~/.ssh/authorized_keys` on the VM. |
| `VM_SSH_KNOWN_HOSTS` | The VM host key line, generated from a trusted connection with `ssh-keyscan -H <vm-host>`. Verify its fingerprint out of band before storing it. |
| `VM_RUNTIME` | Optional: `gpu` (default) or `cpu`. |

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
