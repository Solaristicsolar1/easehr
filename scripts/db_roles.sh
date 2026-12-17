#!/usr/bin/env bash

set +x
set -euo pipefail

# Only the current operating system user can read generated files.
umask 077

runtime=$(openssl rand -hex 32)
migrator=$(openssl rand -hex 32)

case "${1:-}" in
  dev)
    compose=(docker compose)

    service=postgres
    admin=easehr_app
    database=easehr

    # Prevent existing credential files from being overwritten.
    set -C

    printf 'EASEHR_DB_PASSWORD=%s\n' \
      "$runtime" > .env.runtime

    printf 'EASEHR_MIGRATOR_PASSWORD=%s\n' \
      "$migrator" > .env.migrator
    ;;

  test)
    EASEHR_TEST_PASSWORD=$(openssl rand -hex 32)
    export EASEHR_TEST_PASSWORD

    compose=(
      docker compose
      --env-file /dev/null
      -p "easehr-test-$$"
      -f compose.test.yml
    )

    service=postgres_test
    admin=easehr_test
    database=easehr_test

    trap '"${compose[@]}" down' EXIT

    "${compose[@]}" up -d --wait
    ;;

  *)
    echo "Use dev or test"
    exit 2
    ;;
esac

printf '%s\n' \
  "$runtime" \
  "$runtime" \
  "$migrator" \
  "$migrator" |
  "${compose[@]}" exec -T "$service" \
    psql -X -w -1 -v ON_ERROR_STOP=1 \
    -U "$admin" \
    -d "$database" \
    -c '
      CREATE ROLE easehr_runtime
        LOGIN
        NOSUPERUSER
        NOCREATEDB
        NOCREATEROLE
        NOBYPASSRLS;

      CREATE ROLE easehr_migrator
        LOGIN
        NOSUPERUSER
        NOCREATEDB
        NOCREATEROLE
        NOBYPASSRLS;

      GRANT USAGE ON SCHEMA public
        TO easehr_runtime;

      GRANT USAGE, CREATE ON SCHEMA public
        TO easehr_migrator;
    ' \
    -c "
      GRANT CONNECT ON DATABASE $database
        TO easehr_runtime, easehr_migrator;
    " \
    -c "
      DO \$\$
      BEGIN
        IF has_schema_privilege(
            'easehr_runtime',
            'public',
            'CREATE'
        ) THEN
          RAISE EXCEPTION 'Unexpected public CREATE grant';
        END IF;

        IF to_regclass('public.alembic_version') IS NOT NULL THEN
          GRANT SELECT, INSERT, UPDATE, DELETE
          ON public.alembic_version
          TO easehr_migrator;
        END IF;
      END
      \$\$;
    " \
    -c '\password easehr_runtime' \
    -c '\password easehr_migrator'

if [[ $1 == test ]]; then
    export EASEHR_TEST_RUNTIME_PASSWORD="$runtime"
    export EASEHR_TEST_MIGRATOR_PASSWORD="$migrator"

    uv run pytest -q
fi