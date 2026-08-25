#!/usr/bin/env bash
# Start the private, single-VM ClearTerms stack and wait for it to be usable.
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
runtime="${1:-gpu}"
compose_files=(-f docker-compose.yml)

for command in docker curl; do
  if ! command -v "$command" >/dev/null 2>&1; then
    echo "Required command not found: $command" >&2
    exit 1
  fi
done

if ! docker info >/dev/null 2>&1; then
  echo "Docker is not available to this user." >&2
  exit 1
fi

case "$runtime" in
gpu)
  if ! docker info --format '{{json .Runtimes}}' | grep -q '"nvidia"'; then
    echo "The NVIDIA Container Toolkit is not configured (Docker runtime 'nvidia' is absent)." >&2
    exit 1
  fi
  compose_files+=(-f docker-compose.gpu.yml)
  ;;
cpu)
  echo "Starting Ollama in CPU mode; document analysis will be slower."
  ;;
*)
  echo "usage: $0 [gpu|cpu]" >&2
  exit 2
  ;;
esac

# Validates the rendered Compose schema. The stack intentionally has no public
# container ports; optional .env values override its committed local defaults.
docker compose "${compose_files[@]}" config --quiet
docker compose "${compose_files[@]}" up --detach --build --remove-orphans

for attempt in $(seq 1 90); do
  if curl --fail --silent --show-error http://127.0.0.1:8000/ready >/dev/null; then
    echo "ClearTerms is ready. Open it through the SSH tunnel at http://localhost:5173."
    exit 0
  fi
  sleep 2
done

echo "Timed out waiting for /ready. Current service status:" >&2
docker compose "${compose_files[@]}" ps >&2
exit 1
