#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
exec "${PYTHON:-python3}" -X utf8 scripts/demo.py "${1:-}" --env-file "${2:-.env.demo}"
