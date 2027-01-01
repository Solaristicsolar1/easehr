#!/usr/bin/env bash
# Rebuild only the local development database. No Docker volumes are removed.
set +x
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --check && $1 != --delete-all ) ]]; then
    echo 'Usage: bash scripts/reset_local_database.sh [--check | --delete-all]' >&2
    exit 2
fi
source scripts/local_reset_checks.sh
[[ ${1:-} == --delete-all ]] || exit 0

.venv/bin/python - <<'PYTHON'
from easehr.core.config import MigrationSettings

config = MigrationSettings()
if (config.environment != "development" or config.db_name != "easehr"
        or config.db_host not in {"127.0.0.1", "localhost"} or config.db_port != 5432):
    raise SystemExit("Expected the local EaseHR development database.")
PYTHON

admin=("${db[@]}" psql -X -w -v ON_ERROR_STOP=1 -U easehr_app -d postgres)
if [[ $("${admin[@]}" -Atc "SELECT count(*) FROM pg_stat_activity WHERE datname='easehr' AND backend_type='client backend'") != 0 ]]; then
    echo 'Stop EaseHR and close database clients before resetting.' >&2
    exit 1
fi

suffix=$(openssl rand -hex 10)
fresh=easehr_new_$suffix
old=easehr_old_$suffix
"${admin[@]}" -c "CREATE DATABASE $fresh TEMPLATE template0"
cleanup() {
    "${admin[@]}" -c "DROP DATABASE IF EXISTS $fresh"
}
trap cleanup EXIT
newdb=("${db[@]}" psql -X -w -v ON_ERROR_STOP=1 -U easehr_app -d "$fresh")
"${newdb[@]}" -c "CREATE EXTENSION vector WITH SCHEMA public;
    REVOKE CONNECT ON DATABASE $fresh FROM PUBLIC;
    GRANT CONNECT ON DATABASE $fresh TO easehr_runtime,easehr_mailer,easehr_mfa,easehr_migrator;
    GRANT USAGE ON SCHEMA public TO easehr_runtime,easehr_mailer,easehr_mfa;
    GRANT USAGE,CREATE ON SCHEMA public TO easehr_migrator;"
EASEHR_DB_NAME="$fresh" EASEHR_DB_HOST=127.0.0.1 EASEHR_DB_PORT=5432 \
    .venv/bin/python -m alembic upgrade head
[[ $("${newdb[@]}" -Atc 'SELECT count(*) FROM public.users') == 0 ]]
[[ $("${newdb[@]}" -Atc 'SELECT count(*) FROM public.organisations') == 0 ]]
[[ $("${newdb[@]}" -Atc 'SELECT count(*) FROM public.alembic_version') == 1 ]]

mkdir -p "$HOME/easehr-backups"
backup=$(mktemp "$HOME/easehr-backups/before-full-reset-XXXXXXXX.dump")
"${db[@]}" pg_dump -w -U easehr_app -d easehr -Fc > "$backup"
"${db[@]}" pg_restore --file=/dev/null < "$backup"
echo "Readable backup saved to $backup"
# Renames commit together. PostgreSQL refuses the swap if a client reconnected.
"${admin[@]}" -1 -c "ALTER DATABASE easehr RENAME TO $old" \
    -c "ALTER DATABASE $fresh RENAME TO easehr"
trap - EXIT
"${admin[@]}" -c "DROP DATABASE $old"
echo 'Local EaseHR database rebuilt. You can register again.'
