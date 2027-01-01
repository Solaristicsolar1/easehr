# Shared by the two local reset commands. Run from the project root.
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
