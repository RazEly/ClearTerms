#!/usr/bin/env bash
# Create a PostgreSQL dump and a consistent MinIO volume archive on the VM.
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
backup_root="${CLEARTERMS_BACKUP_DIR:-$project_root/backups}"
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
backup_dir="$backup_root/$timestamp"
minio_stopped=0

cleanup() {
  if [[ "$minio_stopped" == "1" ]]; then
    docker compose -f "$project_root/docker-compose.yml" start minio >/dev/null
  fi
}
trap cleanup EXIT

for command in docker sha256sum; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required command not found: $command" >&2
    exit 1
  fi
done

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not available to this user." >&2
  exit 1
fi

umask 077
mkdir -p "$backup_dir"

# A custom-format dump supports selective restore and avoids putting database
# credentials into this script or a host process list.
docker compose -f "$project_root/docker-compose.yml" exec -T db \
  pg_dump -U clearterms -d clearterms --format=custom > "$backup_dir/postgres.dump"

# Stop MinIO briefly so its named-volume archive cannot contain a partially
# written object. `--volumes-from` avoids assuming the Compose project name.
docker compose -f "$project_root/docker-compose.yml" stop minio >/dev/null
minio_stopped=1
minio_container="$(docker compose -f "$project_root/docker-compose.yml" ps -aq minio)"
if [[ -z "$minio_container" ]]; then
  echo "MinIO container not found; PostgreSQL dump is at $backup_dir/postgres.dump" >&2
  exit 1
fi

docker run --rm --volumes-from "$minio_container" alpine:3.20 \
  tar -C /data -czf - . > "$backup_dir/minio-data.tar.gz"
docker compose -f "$project_root/docker-compose.yml" start minio >/dev/null
minio_stopped=0

(cd "$backup_dir" && sha256sum postgres.dump minio-data.tar.gz > SHA256SUMS)
echo "Backup created: $backup_dir"
