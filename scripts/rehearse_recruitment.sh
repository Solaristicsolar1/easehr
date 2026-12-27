#!/usr/bin/env bash
# Run from WSL after the dependencies in docs/WSL_LOCAL_TESTING.md are installed.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
for tool in uv npm docker openssl pdftotext; do
    command -v "$tool" >/dev/null || {
        printf 'Missing %s. Complete the WSL setup first.\n' "$tool" >&2
        exit 1
    }
done
docker compose version >/dev/null
docker info >/dev/null
export UV_LOCKED=true NEXT_TELEMETRY_DISABLED=1
(cd web && npm run build)
mkdir -p .rehearsals
output=$(mktemp -d "$PWD/.rehearsals/recruitment.XXXXXXXX")
EASEHR_TEST_REPLAY_DIR="$output" EASEHR_TEST_WEB=1 \
    PYTEST_ADDOPTS="tests/test_account_web.py::test_vacancy_preview --tb=short" \
    bash scripts/db_roles.sh test
if [[ ! -s "$output/recruitment.html" ]]; then
    echo 'No replay produced. Check the browser and test database setup.' >&2
    exit 1
fi
printf '\nOpen this offline replay in a browser\n%s\n' "$output/recruitment.html"
if command -v wslpath >/dev/null; then
    wslpath -w "$output/recruitment.html"
fi
