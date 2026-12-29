#!/usr/bin/env bash

set +x
set -euo pipefail

# Only the current operating system user can read generated files.
umask 077

create_mailer_role() {
    local secret=$1

    printf '%s\n' "$secret" "$secret" |
        "${compose[@]}" exec -T "$service" \
        psql -X -w -1 -v ON_ERROR_STOP=1 \
        -U "$admin" -d "$database" \
        -c 'CREATE ROLE easehr_mailer LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
            GRANT USAGE ON SCHEMA public TO easehr_mailer;' \
        -c "GRANT CONNECT ON DATABASE $database TO easehr_mailer" \
        -c '\password easehr_mailer'
}


if [[ ${1:-} == mailer ]]; then
    compose=(docker compose)
    service=postgres
    admin=easehr_app
    database=easehr

    git check-ignore -q .env.mailer || {
        echo "Add .env.mailer to .gitignore and ensure it is untracked."
        exit 1
    }

    if [[ -e .env.mailer || -L .env.mailer ]]; then
        echo "Existing .env.mailer preserved. No role changes made."
        exit 1
    fi

    exists=$(docker compose exec -T postgres psql -XwAt \
        -U easehr_app -d easehr \
        -c "SELECT EXISTS (
                SELECT FROM pg_roles
                WHERE rolname='easehr_mailer'
            )")

    [[ $exists == f ]] || {
        echo "Check existing mailer role."
        exit 1
    }

    mailer=$(openssl rand -hex 32)

    (
        set -C

        printf 'EASEHR_MAILER_PASSWORD=%s\n' \
            "$mailer" > .env.mailer
    )

    create_mailer_role "$mailer"

    exit 0
fi

create_mfa_role() {
    local secret=$1

    printf '%s\n' "$secret" "$secret" |
        "${compose[@]}" exec -T "$service" \
        psql -X -w -1 -v ON_ERROR_STOP=1 \
        -U "$admin" -d "$database" \
        -c 'CREATE ROLE easehr_mfa LOGIN
            NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT
            NOREPLICATION NOBYPASSRLS;
            GRANT USAGE ON SCHEMA public TO easehr_mfa;' \
        -c "GRANT CONNECT ON DATABASE $database TO easehr_mfa" \
        -c '\password easehr_mfa'
}


if [[ ${1:-} == mfa ]]; then
    compose=(docker compose)
    service=postgres
    admin=easehr_app
    database=easehr

    git check-ignore -q .env.mfa || {
        echo "Add .env.mfa to .gitignore and ensure it is untracked."
        exit 1
    }

    if [[ -e .env.mfa || -L .env.mfa ]]; then
        echo "Existing .env.mfa preserved. No role changes made."
        exit 1
    fi

    exists=$(docker compose exec -T postgres psql -XwAt \
        -U easehr_app -d easehr \
        -c "SELECT EXISTS (
                SELECT FROM pg_roles
                WHERE rolname='easehr_mfa'
            )")

    [[ $exists == f ]] || {
        echo "Check existing mfa role."
        exit 1
    }

    mfa=$(openssl rand -hex 32)

    (
        set -C

        printf 'EASEHR_MFA_PASSWORD=%s\nEASEHR_MFA_KEY=%s\nEASEHR_DOCUMENT_KEY=%s\nEASEHR_CASE_KEY=%s\n' \
            "$mfa" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" "$(openssl rand -hex 32)" > .env.mfa
    )

    create_mfa_role "$mfa"

    exit 0
fi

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

  test|demo)
    EASEHR_TEST_PASSWORD=$(openssl rand -hex 32)
    export EASEHR_TEST_PASSWORD

    compose=(
      docker compose
      --env-file /dev/null
      -p "easehr-${1}-$(openssl rand -hex 8)"
      -f compose.test.yml
    )

    service=postgres_test
    admin=easehr_test
    database=easehr_test

    trap '"${compose[@]}" down' EXIT

    "${compose[@]}" up -d --wait
    ;;

  *)
    echo "Use dev, mailer, mfa, test or demo"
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
      CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;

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

if [[ $1 == test || $1 == demo ]]; then
    export EASEHR_TEST_RUNTIME_PASSWORD="$runtime"
    export EASEHR_TEST_MIGRATOR_PASSWORD="$migrator"

    mailer=$(openssl rand -hex 32)

    create_mailer_role "$mailer"

    mfa=$(openssl rand -hex 32)
    create_mfa_role "$mfa"
    export EASEHR_TEST_MFA_PASSWORD="$mfa"

    export EASEHR_TEST_MAILER_PASSWORD="$mailer"

    export EASEHR_TEST_MAILPIT_PORT=11025
    export EASEHR_TEST_MAILPIT_URL=http://127.0.0.1:18025

    if [[ $1 == demo ]]; then
        root="$PWD"
        scratch=$(mktemp -d)
        (
            cd "$scratch"
            # Do not inherit real service keys, tracing settings or dotenv files.
            exec env -i PATH="$PATH" HOME="$scratch" PYTHONPATH="$root" \
                EASEHR_ENVIRONMENT=testing EASEHR_DB_HOST=127.0.0.1 \
                EASEHR_DB_NAME=easehr_test EASEHR_DB_PORT=55432 EASEHR_SMTP_PORT=11025 \
                EASEHR_DB_PASSWORD="$runtime" EASEHR_MIGRATOR_PASSWORD="$migrator" \
                EASEHR_MFA_PASSWORD="$mfa" EASEHR_MFA_KEY="$(openssl rand -hex 32)" \
                EASEHR_CASE_KEY="$(openssl rand -hex 32)" EASEHR_DOCUMENT_KEY="$(openssl rand -hex 32)" \
                EASEHR_APPLICATION_KEY="$(openssl rand -hex 32)" \
                "$root/.venv/bin/python" -m scripts.practice
        )
        rmdir "$scratch" 2>/dev/null || true
    else
        uv run pytest -q
    fi
fi
