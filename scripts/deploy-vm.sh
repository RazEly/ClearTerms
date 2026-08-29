#!/usr/bin/env bash
# Start the ClearTerms stack and wait for it to be usable. It is private unless
# the caller explicitly opts into the public-IP mode used by GitHub CD.
set -euo pipefail

project_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$project_root"
. scripts/lib-common.sh
runtime="gpu"
public_ip=""
compose_files=(-f docker-compose.yml)

is_ipv4() {
  local candidate="$1" octet
  local -a octets
  local IFS=.

  [[ "$candidate" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]] || return 1
  read -r -a octets <<<"$candidate"
  for octet in "${octets[@]}"; do
    ((10#$octet <= 255)) || return 1
  done
}

while (($#)); do
  case "$1" in
  gpu | cpu)
    runtime="$1"
    ;;
  --public-ip)
    if (($# < 2)); then
      echo "--public-ip requires a public IPv4 address." >&2
      exit 2
    fi
    public_ip="$2"
    shift
    ;;
  *)
    echo "usage: $0 [gpu|cpu] [--public-ip <public-ipv4>]" >&2
    exit 2
    ;;
  esac
  shift
done

if [[ -n "$public_ip" ]] && ! is_ipv4 "$public_ip"; then
  echo "--public-ip must be a valid IPv4 address, got: $public_ip" >&2
  exit 2
fi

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
  echo "usage: $0 [gpu|cpu] [--public-ip <public-ipv4>]" >&2
  exit 2
  ;;
esac

if [[ -n "$public_ip" ]]; then
  # These environment variables apply only to this deployment process. Keeping
  # them out of .env means local Compose and a normal VM redeploy remain
  # loopback-only by default.
  export CLEARTERMS_FRONTEND_BIND_ADDRESS=0.0.0.0
  export CLEARTERMS_FRONTEND_PORT=80
  export CLEARTERMS_S3_PUBLIC_ENDPOINT_URL="http://${public_ip}"
fi

# Persist a unique set of credentials before Compose initializes any volume.
# Re-runs keep the existing values, which is essential for already-initialized
# PostgreSQL and MinIO data.
export CLEARTERMS_FORCE_UNIQUE_COMPOSE_SECRETS=1
# Demo data is for a fresh local clone only. The Compose seed service remains
# present for a uniform graph but exits immediately on VM/CD deployments.
export CLEARTERMS_COLD_SEED=0
ensure_compose_secrets

if [[ -n "${CLEARTERMS_OPENROUTER_API_KEY:-}" ]]; then
  for setting in CLEARTERMS_OPENROUTER_API_KEY CLEARTERMS_AGENT_MODEL CLEARTERMS_MODEL_VERSION; do
    if [[ -z "${!setting:-}" ]]; then
      echo "${setting} is required when CLEARTERMS_OPENROUTER_API_KEY is set." >&2
      exit 2
    fi
    set_compose_env "$setting" "${!setting}"
  done
fi

# Validates the rendered Compose schema. The stack intentionally has no public
# container ports.
docker compose "${compose_files[@]}" config --quiet
docker compose "${compose_files[@]}" up --detach --build --remove-orphans

for attempt in $(seq 1 90); do
  if curl --fail --silent --show-error http://127.0.0.1:8000/ready >/dev/null; then
    if [[ -n "$public_ip" ]]; then
      echo "ClearTerms is ready at http://${public_ip} (media: http://${public_ip}/media)."
    else
      echo "ClearTerms is ready. Open it through the SSH tunnel at http://localhost:5173."
    fi
    exit 0
  fi
  sleep 2
done

echo "Timed out waiting for /ready. Current service status:" >&2
docker compose "${compose_files[@]}" ps >&2
exit 1
