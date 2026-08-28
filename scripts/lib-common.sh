# Shared helpers for setup.sh and run.sh. Sourced, never executed — no shebang,
# no `set -e` (the sourcing script owns its own error handling).
#
# Everything here concerns the optional repo-root .env, which Docker Compose
# reads automatically and Git ignores. Compose itself has matching local-only
# fallbacks, so a fresh clone can run `docker compose up` without this file.

COMPOSE_SECRETS=(CLEARTERMS_JWT_SECRET POSTGRES_PASSWORD MINIO_ROOT_PASSWORD)

local_compose_secret() {
    case "$1" in
    CLEARTERMS_JWT_SECRET) printf '%s\n' 'dev-jwt-secret-12345678901234567890' ;;
    POSTGRES_PASSWORD) printf '%s\n' 'dev-password' ;;
    MINIO_ROOT_PASSWORD) printf '%s\n' 'dev-password' ;;
    *) return 1 ;;
    esac
}

generate_secret() {
    # 32 bytes as hex — suitable for the production secret values this helper
    # writes during a VM/CD deployment.
    if command -v openssl >/dev/null 2>&1; then
        openssl rand -hex 32
    else
        # Minimal images ship neither openssl nor xxd reliably; od is in coreutils.
        od -An -tx1 -N32 /dev/urandom | tr -d ' \n'
    fi
}

compose_secret_is_set() {
    local name="$1" value

    # An explicitly exported value takes precedence over .env, just as it does
    # for Docker Compose. An empty exported value is therefore still invalid.
    if [[ -v "$name" ]]; then
        [[ -n "${!name}" ]]
        return
    fi

    [[ -f .env ]] || return 1
    value="$(sed -n "s/^[[:space:]]*${name}[[:space:]]*=[[:space:]]*//p" .env | tail -n 1)"
    value="${value%$'\r'}"
    [[ -n "$value" && "$value" != '""' && "$value" != "''" ]]
}

compose_secret_is_local_default() {
    local name="$1" value expected

    # Never replace an explicit caller-provided environment value.
    [[ -v "$name" ]] && return 1
    [[ -f .env ]] || return 1
    value="$(sed -n "s/^[[:space:]]*${name}[[:space:]]*=[[:space:]]*//p" .env | tail -n 1)"
    value="${value%$'\r'}"
    expected="$(local_compose_secret "$name")"
    [[ "$value" == "$expected" ]]
}

check_compose_secrets() {
    local missing=() name

    for name in "${COMPOSE_SECRETS[@]}"; do
        compose_secret_is_set "$name" || missing+=("$name")
    done

    if ((${#missing[@]})); then
        printf 'Missing Docker Compose secret(s): %s\n' "${missing[*]}" >&2
        printf 'Run ./setup.sh, or create the repo-root .env from .env.example and\n' >&2
        printf 'set those values by hand:\n' >&2
        printf '  cp -n .env.example .env\n' >&2
        printf 'Generate each secret with: openssl rand -hex 32\n' >&2
        return 1
    fi
}

set_compose_env() {
    local name="$1" value="$2"

    # Replace an empty entry copied from .env.example. Callers pass generated hex
    # or a hostname, so the value is safe to interpolate into this expression.
    if [[ -f .env ]] && grep -qE "^[[:space:]]*${name}[[:space:]]*=" .env; then
        # BSD sed (macOS) needs an argument to -i; GNU sed takes it joined.
        if sed --version >/dev/null 2>&1; then
            sed -i -E "s|^([[:space:]]*${name}[[:space:]]*=).*|\\1${value}|" .env
        else
            sed -i '' -E "s|^([[:space:]]*${name}[[:space:]]*=).*|\\1${value}|" .env
        fi
    else
        printf '%s=%s\n' "$name" "$value" >> .env
    fi
}

ensure_compose_secrets() {
    # $1 is an optional adjective for the log line — dev mode calls its values
    # development-only; setup.sh passes nothing.
    local label="${1:-}"
    local name value created=0

    if [[ ! -f .env ]]; then
        cp .env.example .env
        created=1
    fi

    # Local secrets should not be readable by other users on the machine. This
    # does not affect a caller-provided environment variable.
    chmod 600 .env

    for name in "${COMPOSE_SECRETS[@]}"; do
        # Compose gives an exported variable precedence over .env. Do not
        # silently generate a value that Compose would then ignore.
        if [[ -v "$name" && -z "${!name}" ]]; then
            printf 'Unset empty exported %s so .env can supply it.\n' "$name" >&2
            return 1
        fi

        # VM/CD exports CLEARTERMS_FORCE_UNIQUE_COMPOSE_SECRETS=1. That lets a
        # copied local template become unique before its production volumes are
        # initialized, while ordinary local helpers preserve the local defaults.
        if ! compose_secret_is_set "$name" || \
            { [[ "${CLEARTERMS_FORCE_UNIQUE_COMPOSE_SECRETS:-}" == "1" ]] && compose_secret_is_local_default "$name"; }; then
            value="$(generate_secret)"
            set_compose_env "$name" "$value"
            printf 'Generated %s%s in .env.\n' "${label:+$label }" "$name"
        fi
    done

    if ((created)); then
        printf 'Created .env from .env.example.\n'
    fi
}

wait_for_backend() {
    # Both run modes publish the backend on :8000. Waiting beats failing: compose
    # returns before the app is serving, and a cold start also pulls the Ollama
    # model that the backend is gated on.
    #
    # /ready, not /health: /health is a liveness probe that answers as soon as
    # the process is up, deliberately staying 200 while the database, storage or
    # model provider are still coming back. Seeding against that would start
    # before Postgres accepts connections. /ready is 503 until all three check
    # out (app/services/readiness.py).
    local timeout="${1:-120}" waited=0

    printf 'Waiting for the backend on :8000'
    while ((waited < timeout)); do
        if curl -sf -m 2 http://localhost:8000/ready >/dev/null 2>&1; then
            printf ' up\n'
            return 0
        fi
        printf '.'
        sleep 1
        ((waited++)) || true
    done

    printf '\n'
    printf 'Backend never became ready on http://localhost:8000/ready.\n' >&2
    # The body names the failing dependency (database / storage / llm), which
    # beats making the caller go read container logs to find out which one.
    curl -s -m 5 http://localhost:8000/ready >&2 && printf '\n' >&2
    return 1
}
