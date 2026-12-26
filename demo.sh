#!/usr/bin/env bash
# Sets up everything and opens the demo. Safe to run again: it keeps your passwords, your records and the download.
set -euo pipefail
cd "$(dirname "$0")"

stop() { echo "$1" >&2; exit 1; }
for tool in docker uv go npm curl openssl; do
  command -v "$tool" > /dev/null || stop "Please install $tool first. The README lists what you need."
done
docker info > /dev/null 2>&1 || stop "Docker is not running. Open it and try again."
if curl -s -o /dev/null http://127.0.0.1:8000; then stop "Something is already running on port 8000. Stop it and try again."; fi

if [ ! -e .env ]; then
  project=$(RECOURSE_UNSEAL_KEY=- RECOURSE_OPERATOR_TOKEN=- RECOURSE_WORKER_TOKEN=- docker compose config --format json | sed -n 's/^  "name": "\(.*\)",*$/\1/p')
  [ -n "$project" ] || stop "Docker Compose did not say what this project is called."
  # A new key could not open what the old one locked.
  if docker volume inspect "${project}_vault" > /dev/null 2>&1; then
    stop "The vault holds saved keys, but .env, which unlocks them, is missing. Put your copy of .env back.
If you do not need the old records, delete them with: docker volume rm ${project}_vault ${project}_db"
  fi
  (umask 077; for name in UNSEAL_KEY OPERATOR_TOKEN WORKER_TOKEN; do echo "RECOURSE_$name=$(openssl rand -hex 32)"; done > .env.new)
  mv .env.new .env
  echo "Made .env. Keep a copy: without it the records cannot be read again."
fi

docker compose up -d --wait
if [ ! -s data/vermont.csv ]; then
  mkdir -p data
  curl --fail --retry 3 -L -o data/vermont.csv.part 'https://ffiec.cfpb.gov/v2/data-browser-api/view/csv?states=VT&years=2023&actions_taken=1,3'
  mv data/vermont.csv.part data/vermont.csv
fi
npm --prefix console ci
npm --prefix console run build

open=$(command -v open || command -v xdg-open || true)
if [ -n "$open" ]; then
  (for _ in $(seq 120); do sleep 1; if curl -s -o /dev/null http://127.0.0.1:8000; then exec "$open" http://127.0.0.1:8000; fi; done) &
fi
exec uv run python -m faultlab.demo data/vermont.csv
