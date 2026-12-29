#!/usr/bin/env bash
# Interactive, disposable practice with isolated mail and database containers.
set -euo pipefail
cd "$(dirname "$0")/.."
if ss -H -ltn | grep -E ':(8001|8766|55432|11025|18025) ' >/dev/null; then
    echo "Stop the recruitment launcher or any other service on 8001, 8766, 55432, 11025 or 18025 first." >&2
    exit 1
fi
uv sync --locked
(
    cd web
    if [[ ! -x node_modules/.bin/next ]]; then npm ci --ignore-scripts; fi
    npm run build
)
exec bash scripts/db_roles.sh demo
