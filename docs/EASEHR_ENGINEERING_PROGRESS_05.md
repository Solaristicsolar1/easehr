# Phase 5.3C — Verify an email address

Imagine the office sends you a ticket. Your email app may open the
envelope first to check it for danger. Opening it must never spend the
ticket. You have to press **Confirm my email** yourself.

## Try it locally

Use an existing unverified test user with a made-up address. This API
does not create accounts. With local database roles configured, start
PostgreSQL and Mailpit, back up your development database and apply
migration 0007. Keep the default verification URL in .env.example.

```sh
docker compose up -d postgres mailpit
uv run alembic upgrade head
uv run uvicorn easehr.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

In a second terminal run the [worker](EASEHR_ENGINEERING_PROGRESS_04.md).

```sh
uv run python -m easehr.modules.authentication.outbox
```

In another terminal, replace the sample address with your test user's address.

```sh
curl -i http://127.0.0.1:8000/api/v1/auth/email-verification/request \
  -H 'Content-Type: application/json' \
  --data '{"email":"sample@example.com"}'
```

Open http://127.0.0.1:8025 and follow the newest email link. Press the
button once. This confirms the address only. It grants no session, job
title or company access. Reopen the email to retry if you reload the page.

## API behaviour

All routes start with `/api/v1/auth/email-verification`. Send POST fields
as JSON with a Content-Length of at most 2048 bytes. Extra fields are rejected.

| Method and path | Input | Result |
| --- | --- | --- |
| POST /request or /resend | email | 202 for any well-formed address, even if unknown, disabled, already verified or held by a cooldown. This protects account privacy. |
| GET /confirm | No input needed | 200 with a confirmation page. No account change. |
| POST /confirm | token, 64 lowercase hexadecimal characters | 200 once. An expired, used or unknown ticket gets the same 400 error. |

The link carries the ticket after a # sign. Browsers keep that part out of
the initial HTTP request. The page clears it from the address bar and sends
it in the POST body only after a click. Never put a ticket in a query string.
Links generated before this change need a fresh resend. Use JavaScript and
the original email link. A mail service that removes fragments can break it.

## Safeguards and trade-offs

- PostgreSQL counts up to 20 requests and resends combined per minute
  per IPv4 address or IPv6 /64. Confirmation has a separate 20. A 429
  response means wait 60 seconds. A database outage gives 503.
- Up to five valid requests per address in one hour reach the account
  lookup. Later requests silently return 202. Issuance still has a
  60-second cooldown. These starting limits can affect shared networks
  or delay a legitimate resend. Review real traffic before public release.
- The database stores hashed counter keys. These can still be guessed.
  Expired rows are cleaned in small batches on later traffic. They may
  remain while the service is idle. The runtime role calls narrow database
  functions without permission to browse the user or counter tables.
- The API logs event names for requests, confirmations, denials and
  outages. These logs are not a durable audit history. Keep request bodies,
  complete links and database parameters out of external logs.
- Before public use, configure trusted proxy addresses, HTTPS, request
  size limits and upstream traffic controls. Check timing differences,
  mail link rewriting and cross-account abuse. A link scanner that actively
  clicks buttons can still submit a form. Future registration must ensure
  that confirming an address never activates someone else's credentials.

Run `bash scripts/db_roles.sh test`. The [API tests](../tests/test_verification_api.py)
cover the outbox and Mailpit, simultaneous confirmations, expired links,
rate limits, redaction, unavailable counters and restricted database roles.
