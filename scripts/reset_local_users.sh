#!/usr/bin/env bash
# Local Compose only. The default action is a read-only count.
set +x
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."

if [[ $# -gt 1 || ( $# -eq 1 && $1 != --check && $1 != --delete-users ) ]]; then
    echo 'Usage: bash scripts/reset_local_users.sh [--check | --delete-users]' >&2
    exit 2
fi
if [[ -f .env ]] && grep -Eq '^[[:space:]]*EASEHR_ENVIRONMENT=' .env && ! grep -qx 'EASEHR_ENVIRONMENT=development' .env; then
    echo 'Requires the local development environment.' >&2
    exit 1
fi
endpoint=$(docker context inspect --format '{{.Endpoints.docker.Host}}')
if [[ ${DOCKER_HOST:-$endpoint} != unix://* || $endpoint != unix://* ||
      ${EASEHR_ENVIRONMENT:-development} != development ||
      $(docker compose port postgres 5432) != 127.0.0.1:5432 ]]; then
    echo 'Only the local development Compose database is supported.' >&2
    exit 1
fi
id=$(docker compose ps -q postgres)
[[ -n $id && $(docker inspect --format '{{.Name}}' "$id") == /easehr-postgres ]] || exit 1
db=(docker exec -i "$id")
sql=("${db[@]}" psql -X -w -v ON_ERROR_STOP=1 -U easehr_app -d easehr)
"${sql[@]}" <<'SQL'
SELECT (SELECT count(*) FROM public.users) AS users,
       (SELECT count(*) FROM public.signups) AS unfinished_signups,
       (SELECT count(*) FROM public.company_requests) AS pending_companies,
       (SELECT count(*) FROM public.organisations) AS companies,
       (SELECT count(*) FROM public.memberships) AS memberships;
SQL
[[ ${1:-} == --delete-users ]] || exit 0
mkdir -p "$HOME/easehr-backups"
backup=$(mktemp "$HOME/easehr-backups/before-registration-XXXXXXXX.dump")
"${db[@]}" pg_dump -w -U easehr_app -d easehr -Fc > "$backup"
"${db[@]}" pg_restore --file=/dev/null < "$backup"
echo "Readable backup saved to $backup"
"${sql[@]}" -1 -f - <<'SQL'
SET LOCAL lock_timeout = '5s';
LOCK TABLE public.organisations, public.memberships, public.users, public.signups,
    public.company_requests, public.password_credentials IN ACCESS EXCLUSIVE MODE;
DO $$
BEGIN
    IF current_database() <> 'easehr' OR current_user <> 'easehr_app' THEN
        RAISE EXCEPTION 'Unexpected database or account';
    END IF;
    IF EXISTS (SELECT FROM public.organisations) OR EXISTS (SELECT FROM public.memberships) THEN
        RAISE EXCEPTION 'Existing company or membership found. No users removed.';
    END IF;
    IF EXISTS (SELECT FROM pg_stat_activity WHERE datname=current_database()
               AND pid<>pg_backend_pid() AND backend_type='client backend') THEN
        RAISE EXCEPTION 'Stop EaseHR and close other database sessions first.';
    END IF;
END $$;
DELETE FROM public.company_requests;
DELETE FROM public.signups;
DELETE FROM public.password_credentials;
DELETE FROM public.users;
DO $$
BEGIN
    IF EXISTS (SELECT FROM public.users) OR EXISTS (SELECT FROM public.signups)
       OR EXISTS (SELECT FROM public.login_sessions) OR EXISTS (SELECT FROM public.passkeys)
       OR EXISTS (SELECT FROM public.mfa_factors) OR EXISTS (SELECT FROM public.password_credentials)
       OR EXISTS (SELECT FROM public.company_requests) OR EXISTS (SELECT FROM public.passkey_challenges) THEN
        RAISE EXCEPTION 'Registration state remains. Rolling back.';
    END IF;
END $$;
SELECT count(*) AS remaining_users FROM public.users;
SQL
echo 'Reset committed. Start a new signup and use only the newest Mailpit message.'
