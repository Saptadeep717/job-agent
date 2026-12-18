#!/usr/bin/env bash
# Start everything job-agent needs, from any directory:
#   ./scripts/start.sh
# Starts Docker (macOS), the database, applies migrations, and checks the setup.
# Safe to run any time; it changes nothing that is already running.
set -euo pipefail

cd "$(dirname "$0")/.."

UV="$(command -v uv || true)"
if [[ -z "$UV" && -x "$HOME/.local/bin/uv" ]]; then UV="$HOME/.local/bin/uv"; fi
if [[ -z "$UV" ]]; then
  echo "uv not found. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2
  exit 1
fi

if ! docker info >/dev/null 2>&1; then
  if [[ "$(uname)" == "Darwin" ]]; then
    echo "Starting Docker Desktop..."
    open -a Docker
  else
    echo "Docker is not running. Start it (e.g. 'sudo systemctl start docker') and re-run." >&2
    exit 1
  fi
  for _ in $(seq 1 60); do
    docker info >/dev/null 2>&1 && break
    sleep 2
  done
  docker info >/dev/null 2>&1 || { echo "Docker did not start within 2 minutes." >&2; exit 1; }
fi
echo "Docker: running"

docker compose up -d db >/dev/null
for _ in $(seq 1 30); do
  status="$(docker inspect -f '{{.State.Health.Status}}' "$(docker compose ps -q db)" 2>/dev/null || true)"
  [[ "$status" == "healthy" ]] && break
  sleep 2
done
[[ "${status:-}" == "healthy" ]] || { echo "Database did not become healthy; see: docker compose logs db" >&2; exit 1; }
echo "Database: healthy"

"$UV" sync --quiet
"$UV" run alembic upgrade head >/dev/null 2>&1 && echo "Migrations: up to date"
"$UV" run job-agent check-config --db
"$UV" run job-agent schedule sync      # applies SCHEDULE_ENABLED / SCHEDULE_TIME from .env

cat <<'MSG'

Ready. Next:
  claude            then type /hunt     (fetches if stale, scores, summarises)
                    or /apply           (pick a job ID, apply, say done)
  ./scripts/jobs.sh                     (apply loop without Claude)
  uv run job-agent jobs | pending | tracker | report
MSG
