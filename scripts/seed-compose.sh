#!/bin/sh
# Compose entrypoint for the local cold seed. The marker lives in a named
# volume, so ordinary `docker compose stop` / `up` cycles do not replay the
# seed corpus or its deliberate backdating pass.
set -eu

marker=/seed-state/cold-seed-complete

if [ "${CLEARTERMS_COLD_SEED:-1}" != "1" ]; then
  echo 'Cold seed disabled for this deployment.'
  exit 0
fi

if [ -f "$marker" ]; then
  echo 'Cold seed already completed for these local volumes.'
  exit 0
fi

echo 'Waiting for the backend before cold seeding'
attempt=0
until python -c '
from urllib.request import urlopen
with urlopen("http://backend:8000/ready", timeout=2) as response:
    raise SystemExit(0 if response.status == 200 else 1)
' >/dev/null 2>&1; do
  attempt=$((attempt + 1))
  if [ "$attempt" -ge 900 ]; then
    echo 'Backend did not become ready within 15 minutes; cold seed was not applied.' >&2
    exit 1
  fi
  sleep 1
done

uv run --no-sync python /scripts/seed.py \
  --base-url http://backend:8000 \
  --web-url http://localhost:5173 \
  --database-url "$CLEARTERMS_SEED_DATABASE_URL"

touch "$marker"
echo 'Cold seed completed.'
