#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")/.."
ENV_FILE="${1:-.env.test}"
"${PYTHON:-python3}" -X utf8 scripts/validate_env.py "$ENV_FILE" --test
docker compose --env-file "$ENV_FILE" stop backend frontend
docker compose --env-file "$ENV_FILE" up -d --wait mysql
docker compose --env-file "$ENV_FILE" build backend frontend
if [[ "$(uname -s)" == MINGW* ]]; then
  contracts_mount="$(pwd -W)/docs/contracts:/contracts:ro"
else
  contracts_mount="$PWD/docs/contracts:/contracts:ro"
fi
MSYS_NO_PATHCONV=1 docker compose --env-file "$ENV_FILE" run --rm --no-deps --volume "$contracts_mount" backend sh -c 'ruff check . && python scripts/check_layers.py && python -m scripts.export_contracts --output /contracts --check && python -m scripts.migrate && python -m pytest -q --tb=short'
echo 'Lint, layer checks, MySQL backend tests and frontend lint/build passed.'
echo 'Restart test services before E2E (npm run test:e2e). Stage 4 editor/types/import/history are implemented; scenes and E1/E3 remain future tasks.'
