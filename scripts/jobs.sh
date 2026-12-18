#!/usr/bin/env bash
# Apply to jobs from the terminal — no Claude needed:
#   ./scripts/jobs.sh            (or: ./scripts/jobs.sh --no-fetch to skip fetching)
#
# 1. Starts Docker + the database, fetches new jobs (if the last fetch is over 12 h old) and
#    reads Gmail job alerts (if signed in) — the same as `job-agent daily`.
# 2. Shows open jobs you haven't applied to: Claude-scored ones first, then the rest by
#    pre-score (no scoring needed to apply).
# 3. Type a job ID: Greenhouse/Lever/Ashby forms are filled in Chrome (`fill`); other links
#    get the company-named resume and open in your browser (`apply`). You review and submit;
#    then answer "Submitted?" and it is recorded (follow-up in 7 days).
# Company-specific questions ("Why us?") need Claude: use /apply in Claude Code for those.
set -euo pipefail

cd "$(dirname "$0")/.."

UV="$(command -v uv || true)"
if [[ -z "$UV" && -x "$HOME/.local/bin/uv" ]]; then UV="$HOME/.local/bin/uv"; fi
[[ -n "$UV" ]] || { echo "uv not found. Install it: curl -LsSf https://astral.sh/uv/install.sh | sh" >&2; exit 1; }
ja() { "$UV" run --quiet job-agent "$@"; }

echo "Starting job-agent..."
./scripts/start.sh >/dev/null
if [[ "${1:-}" != "--no-fetch" ]]; then
  echo "Fetching new jobs and Gmail alerts (skipped if fetched in the last 12 h)..."
  ja daily || echo "(some fetch steps failed — showing the jobs already found)"
fi

limit=30
while true; do
  echo
  ja jobs --limit "$limit"
  echo
  echo "Type a job ID to apply · m = show more · s <ID> = skip a job · q = quit"
  read -r -p "> " cmd arg || exit 0
  case "$cmd" in
    q | Q | quit | exit) exit 0 ;;
    "") continue ;;
    m | M) limit=$((limit + 30)); continue ;;
    s | S)
      if [[ "$arg" =~ ^[0-9]+$ ]]; then ja skip "$arg" --reason "skipped in jobs.sh"; else echo "usage: s <ID>"; fi
      continue ;;
  esac
  if ! [[ "$cmd" =~ ^[0-9]+$ ]]; then
    echo "Type a job ID (the number in the first column)."
    continue
  fi
  id="$cmd"
  set +e
  ja fill "$id"          # fills the form in Chrome; asks "Did you submit?" itself
  rc=$?
  set -e
  if [[ $rc -eq 3 ]]; then   # not a Greenhouse/Lever/Ashby form: apply on the site yourself
    ja apply "$id" || continue
    read -r -p "Did you submit the application? (y/N) " yn || exit 0
    if [[ "$yn" =~ ^[Yy] ]]; then
      read -r -p "Confirmation/reference id (blank if none): " ref || ref=""
      if [[ -n "$ref" ]]; then ja done "$id" --ref "$ref"; else ja done "$id"; fi
    else
      echo "Not recorded. Later: job-agent done $id"
    fi
  elif [[ $rc -ne 0 ]]; then
    echo "Something went wrong above. You can still apply manually: job-agent apply $id"
  fi
done
