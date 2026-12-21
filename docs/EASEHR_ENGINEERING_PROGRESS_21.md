# Phase 6.1 — Verify a work email

The new website lets someone prove they can open a work inbox. It does
not create an account or sign anyone in. Use fictional data on your own
computer. The practice server on port 8765 stays separate.

See the [desktop view](screenshots/verification-light.jpg) and
[mobile dark theme](screenshots/verification-dark.jpg).

## Run it

Use Node 24, npm, uv and the existing local database roles. Start PostgreSQL
and Mailpit as described in the [project guide](../README.md). Back up any
development data before applying migrations. From the repository root run

```sh
uv sync --locked
uv run alembic upgrade head
cd web
npm ci --ignore-scripts
npm run build
cd ..
uv run uvicorn scripts.serve_web:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log
```

Start the [mail worker](EASEHR_ENGINEERING_PROGRESS_04.md) in another
terminal from the same repository. Set the link for this worker only.

```sh
EASEHR_VERIFICATION_URL=http://127.0.0.1:8000/ uv run python -m easehr.modules.authentication.outbox
```

1. Open [EaseHR](http://127.0.0.1:8000/). The moon or sun changes the theme
   for this visit. Reloading follows the device setting.
2. Enter an existing, eligible fictional user's email. Every valid request
   shows the same reply so nobody can use it to look up staff.
3. Open [Mailpit](http://127.0.0.1:8025), the local test inbox. Open the
   newest link and select **Confirm email**. Opening the link alone does
   not confirm it. The address bar clears the secret after the page loads.
4. If you have no test account, use the automated check below. It creates
   a temporary account in an isolated database and tests the entire flow.

## Check the work

Build first, stop other test runs, then run from the repository root

```sh
(cd web && npm test && npm audit)
EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test
```

The [client tests](../web/tests/client.mjs) check health, timeouts, limits
and unexpected replies. The [browser test](../tests/test_web.py) uses
Chromium, PostgreSQL and Mailpit. GitHub runs both on each push.

## What protects this page?

FastAPI serves the static Next.js export and API on one local origin.
The [local server](../scripts/serve_web.py) checks the host, peer and
POST origin. It serves only the page, icon and compiled static assets
alongside the existing API. Keep it on loopback. Do not publish it.

The page loads fonts and art locally. Its security policy blocks frames,
external scripts and native form submission. JavaScript sends JSON without
cookies or redirects. No email or token goes into browser storage. A timeout
leaves the result unknown. The client never retries automatically.

The [design guide](../DESIGN.md) defines colours. Keep the matching
[CSS tokens](../web/src/styles/tokens.css) in sync. Rebuild after edits.
Use a current browser with CSS light-dark support. The agent accent stays
unused here because verification is a regular account action.
