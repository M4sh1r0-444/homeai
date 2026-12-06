#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"
ENV_FILE="${1:-.env}"
"${PYTHON:-python3}" -X utf8 scripts/validate_env.py "$ENV_FILE"
docker info --format '{{.ServerVersion}}'
docker compose --env-file "$ENV_FILE" up --build -d --wait --wait-timeout 180
echo 'Services ready. Open APP_ORIGIN from the configuration. Data was not reset.'
