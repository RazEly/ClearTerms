#!/usr/bin/env bash
# One-time setup for a machine that has never run ClearTerms.
#
#   ./setup.sh                       install prerequisites, write .env, build,
#                                    start the stack, seed it with demo data
#   ./setup.sh --public-host 10.0.0.7
#   ./setup.sh --no-seed --yes
#
# Everything after this is `./run.sh docker`.
#
# Safe to re-run: anything already installed is skipped, an existing .env keeps
# every value it has, and the seeder dedupes against what is already there.
set -euo pipefail
cd "$(dirname "$0")"

. scripts/lib-common.sh

# --- arguments ------------------------------------------------------------

public_host="${PUBLIC_HOST:-}"
public_host_given=0
seed=1
assume_yes=0

usage() {
    sed -n '2,10p' "$0" | sed 's/^# \{0,1\}//'
    cat <<'USAGE'

options:
  --public-host HOST  Host the browser uses to reach MinIO for images. Use the
                      machine's hostname or IP when others will browse the app
                      from elsewhere; omit it on a laptop. Hostname or IP only,
                      no scheme and no port.
  --no-seed           Skip the demo data (and the uv install it needs).
  --yes               Assume yes: never prompt. For unattended runs.
  -h, --help          This text.
USAGE
}

while (($#)); do
    case "$1" in
    --public-host)
        [[ $# -ge 2 ]] || { printf -- '--public-host needs a value\n' >&2; exit 2; }
        public_host="$2"
        public_host_given=1
        shift 2
        ;;
    --public-host=*)
        public_host="${1#*=}"
        public_host_given=1
        shift
        ;;
    --no-seed) seed=0; shift ;;
    --yes | -y) assume_yes=1; shift ;;
    -h | --help) usage; exit 0 ;;
    *) printf 'unknown option: %s\n' "$1" >&2; usage >&2; exit 2 ;;
    esac
done

# --- helpers --------------------------------------------------------------

step() { printf '\n==> %s\n' "$1"; }
note() { printf '    %s\n' "$1"; }

confirm() {
    # Non-interactive (CI, `curl | bash`, nohup) must not block on a prompt that
    # nobody can answer, so absent a TTY the answer is no and the caller reports
    # what to do by hand.
    ((assume_yes)) && return 0
    [[ -t 0 ]] || return 1

    local reply
    read -r -p "    $1 [y/N] " reply
    [[ "$reply" == [yY] || "$reply" == [yY][eE][sS] ]]
}

have() { command -v "$1" >/dev/null 2>&1; }

# Package manager for the base tools. Only apt is automated; everything else
# reports what is missing and stops, rather than guessing at a package name.
apt_install() {
    step "Installing $* with apt"
    sudo apt-get update -qq
    sudo apt-get install -y -qq "$@"
}

primary_ip() {
    case "$os" in
    linux) hostname -I 2>/dev/null | awk '{print $1}' ;;
    macos) ipconfig getifaddr en0 2>/dev/null || true ;;
    esac
}

# --- platform -------------------------------------------------------------

case "$(uname -s)" in
Linux) os=linux ;;
Darwin) os=macos ;;
*) os=other ;;
esac

if [[ "$os" == linux ]] && ! have apt-get; then
    # Fedora, Arch, Alpine and friends: the checks below still run, but nothing
    # is installed automatically.
    os=other
fi

# --- base tools -----------------------------------------------------------

step "Checking base tools"
missing=()
for tool in curl openssl git; do
    have "$tool" || missing+=("$tool")
done

if ((${#missing[@]})); then
    if [[ "$os" == linux ]]; then
        apt_install "${missing[@]}"
    else
        printf 'Missing: %s\n' "${missing[*]}" >&2
        printf 'Install them and re-run.\n' >&2
        exit 1
    fi
else
    note "curl, openssl, git present"
fi

# --- docker ---------------------------------------------------------------

step "Checking Docker"
if have docker; then
    note "docker present ($(docker --version 2>/dev/null || echo 'version unknown'))"
elif [[ "$os" == linux ]]; then
    note "Docker is not installed."
    note "This runs Docker's own installer: curl -fsSL https://get.docker.com | sh"
    if ! confirm "Install Docker now?"; then
        printf 'Docker is required. Install it and re-run.\n' >&2
        exit 1
    fi
    curl -fsSL https://get.docker.com | sudo sh
    # Docker's installer already starts the service on a systemd host. Not fatal
    # where systemd is absent (WSL, a container) — the daemon probe below is the
    # real verdict either way.
    sudo systemctl enable --now docker || true
    # Lets this user talk to the daemon without sudo — but only in a *new*
    # login shell; see the group probe below for what this run does meanwhile.
    sudo usermod -aG docker "$USER"
    docker_group_added=1
else
    printf 'Docker is not installed.\n' >&2
    if [[ "$os" == macos ]]; then
        if have brew; then
            printf 'Install it with: brew install --cask docker\n' >&2
        else
            printf 'Install Docker Desktop: https://www.docker.com/products/docker-desktop/\n' >&2
        fi
        printf 'Then start Docker Desktop and re-run this script.\n' >&2
    else
        printf 'Install Docker Engine and the Compose plugin, then re-run.\n' >&2
    fi
    exit 1
fi

if ! docker compose version >/dev/null 2>&1; then
    printf 'The `docker compose` plugin is missing (Compose v1 `docker-compose` is not enough).\n' >&2
    printf 'See https://docs.docker.com/compose/install/\n' >&2
    exit 1
fi

# `usermod -aG` does not change the group set of an already-running shell, so a
# just-installed Docker still needs sudo until the user logs out and back in.
# Use sudo for the rest of this run rather than making them re-run the script.
docker=(docker)
if ! docker info >/dev/null 2>&1; then
    # Only worth trying on Linux: Docker Desktop never needs sudo, so on macOS
    # this would just prompt for a password that cannot help.
    if [[ "$os" == linux ]] && sudo docker info >/dev/null 2>&1; then
        docker=(sudo docker)
        needs_relogin=1
        note "Talking to Docker through sudo for this run."
    else
        printf 'The Docker daemon is not reachable.\n' >&2
        if [[ "$os" == macos ]]; then
            printf 'Start Docker Desktop and re-run.\n' >&2
        else
            printf 'Try: sudo systemctl start docker\n' >&2
        fi
        exit 1
    fi
fi

# --- uv -------------------------------------------------------------------

if ((seed)); then
    step "Checking uv"
    if have uv; then
        note "uv present ($(uv --version 2>/dev/null || echo 'version unknown'))"
    else
        note "uv is not installed (needed only to run the seeder)."
        note "This runs Astral's installer: curl -LsSf https://astral.sh/uv/install.sh | sh"
        if confirm "Install uv now?"; then
            curl -LsSf https://astral.sh/uv/install.sh | sh
            # The installer appends to the shell profile, which this process has
            # already read — put it on PATH so the seed step below finds it.
            export PATH="$HOME/.local/bin:$PATH"
            have uv || { printf 'uv still not on PATH after install.\n' >&2; exit 1; }
        else
            note "Skipping the seed step; run ./run.sh seed later."
            seed=0
        fi
    fi
fi

# --- .env -----------------------------------------------------------------

step "Writing .env"
ensure_compose_secrets

# PUBLIC_HOST is what presigned image URLs are built from, and the browser is
# what resolves them — so it has to name a host the *viewer* can reach. Empty
# falls back to localhost in docker-compose.yml, which is right on a laptop and
# wrong on a shared machine, where it points every viewer at their own computer.
if ((public_host_given)); then
    set_compose_env PUBLIC_HOST "$public_host"
    note "PUBLIC_HOST=$public_host"
elif compose_secret_is_set PUBLIC_HOST; then
    public_host="$(sed -n 's/^[[:space:]]*PUBLIC_HOST[[:space:]]*=[[:space:]]*//p' .env | tail -1)"
    note "PUBLIC_HOST already set to ${public_host:-<exported>}"
else
    detected="$(primary_ip)"
    if [[ -t 0 ]] && ((!assume_yes)); then
        read -r -p "    Host others will browse from [${detected:-localhost}]: " answer
        public_host="${answer:-${detected:-localhost}}"
        set_compose_env PUBLIC_HOST "$public_host"
        note "PUBLIC_HOST=$public_host"
    else
        note "PUBLIC_HOST left empty — image URLs will point at localhost."
        note "If others browse this machine, re-run with --public-host ${detected:-<ip>}."
    fi
fi

# --- build and start ------------------------------------------------------

step "Building and starting the stack"
note "First run takes around ten minutes: two image builds plus the qwen2.5:0.5b"
note "model pull that the backend waits on."
"${docker[@]}" compose up -d --build

step "Waiting for the backend"
if ! wait_for_backend 900; then
    printf 'Check the logs: docker compose logs backend\n' >&2
    exit 1
fi

# --- seed -----------------------------------------------------------------

if ((seed)); then
    step "Seeding demo data"
    uv run --project backend python scripts/seed.py
fi

# --- summary --------------------------------------------------------------

host="${public_host:-localhost}"
step "Done"
printf '    App:     http://%s:5173\n' "$host"
printf '    MinIO:   http://%s:9001 (console)\n' "$host"
((seed)) || printf '    Seed it any time with: ./run.sh seed\n'

if [[ "$host" != localhost ]]; then
    printf '\n    Open ports 5173 and 9000 in the firewall: 5173 serves the app, and the\n'
    printf '    browser fetches images straight from MinIO on 9000. Port 8000 stays\n'
    printf '    internal — nginx proxies /api over the Compose network.\n'
fi

if [[ -n "${needs_relogin:-}" || -n "${docker_group_added:-}" ]]; then
    printf '\n    Log out and back in before running ./run.sh docker — you were added to the\n'
    printf '    docker group, and a running shell does not pick that up.\n'
fi

printf '\n    Restart it any time with: ./run.sh docker\n'
