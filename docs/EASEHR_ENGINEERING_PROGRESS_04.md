# Phase 5.3B.4 — Reliable local verification email

Think of a school office with a list of letters to send. The office writes
a pupil's ID on the list. A helper takes a turn, makes a fresh one-use
ticket and posts it. If the helper goes home before finishing, another
helper can take over after two minutes.

PostgreSQL keeps the list. A **worker** is the program that checks it.
The **lease** is the worker's temporary right to finish one job.

## Using the queue

With the development roles configured, PostgreSQL and Mailpit running,
and a verified database backup, apply migration 0006 and start the local
worker from the repository root.

```sh
uv run alembic upgrade head
uv run python -m easehr.modules.authentication.outbox
```

The worker uses the mailer role from the environment or .env.mailer.
Keep the environment set to development or testing. Use fake accounts
and view captured messages at http://127.0.0.1:8025. Stop with Ctrl+C.
A stopped worker leaves the list in the database. Downgrading past
0006 drops the list, so stop workers and resolve pending work first.

The future registration service should use the following pattern, with
an authorised user ID and an existing session factory.

```python
from easehr.modules.authentication.outbox import enqueue_verification

async with sessions.begin() as session:
    # Make the related business change in this same transaction.
    await enqueue_verification(session, user_id)
```

If the transaction rolls back, no request survives. The call deliberately
gives no information about account eligibility. The public API is still
pending. Existing callers of deliver_verification send directly and bypass
the queue. Use just one path for each request.

## What happens to a request?

| State | Meaning | Next step |
| --- | --- | --- |
| queued | Waiting for a turn | Workers skip locked rows so they can pick different jobs. |
| sending | A worker has two minutes to finish | Commit the ticket fingerprint before contacting Mailpit. Ignore late results from an old lease. |
| sent | The mail server accepted the message | This does not prove that a person opened it. |
| dead | Permanent failure or five attempts used | Investigate before requesting another delivery. |

A temporary failure waits 1, 2, 4 and then 8 minutes. A permanent SMTP
rejection stops retries. A worker crash leaves a lease that can expire.
After a fifth crash, the next poll marks the job dead. Requests during
active work are combined. A new eligible request can reuse a finished
slot after the existing 60-second issuance cooldown.

## What could still go wrong?

- The server might accept a message just before a crash. Another email
  may arrive. Each retry replaces the previous ticket. Only the most
  recently issued ticket works, and it expires after 30 minutes. If that
  email never arrives, a fresh request may be needed.
- Changing an address, disabling the account or verifying it removes the
  job. An email already in flight cannot be recalled. The old ticket
  cannot verify the new address.
- The queue stores a user ID, state, attempt count, due time and claim ID.
  It holds no address, raw ticket or message. Keep Mailpit and logs private.
  Runtime may request work. Only the mailer among application roles may
  claim and finish jobs. Neither role gets direct table access.
- The worker logs status without message contents. A trusted database
  operator can check counts with the query below. This is a snapshot,
  not a permanent audit history.

```sql
SELECT state, count(*) FROM public.verification_outbox GROUP BY state;
```

## Evidence and next steps

Run `bash scripts/db_roles.sh test` for the isolated suite.
[Outbox tests](../tests/test_outbox.py) simulate crashes by cancelling
delivery and moving database timestamps forward. They also check role
restrictions, duplicate requests, retry limits, address changes and a
real local SMTP handoff. These tests do not simulate an entire machine
losing power.

Before live delivery, add operational alerts, production transport security,
request throttling and a reviewed recovery procedure. The next application
step is the verification API with generic responses and safe confirmation.
