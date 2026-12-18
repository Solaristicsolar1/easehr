# Phase 5.3B.3A — Keeping verification links private

**Decision** — Continue local testing with made-up accounts. Keep public
registration closed until the controls below are in place.

This review started from commit `5f04489`. It covers the password helpers,
database roles, verification flow, local email and debug settings. It does
not certify a deployment or assess the security of a live system.

## Think of the link as a one-use ticket

Anyone holding a valid ticket can use it. The ticket proves someone has
access to the link. It cannot prove who they are or which company's records
they should see. Logging in and checking permissions are separate jobs.

1. EaseHR makes a random ticket. The database keeps a fingerprint of it
   called a hash. The original ticket goes in the email.
2. Mailpit catches the email on the developer's computer. Anyone who can
   read that inbox can also read the ticket. Use fake data.
3. When the application asks PostgreSQL to check a ticket, PostgreSQL
   compares fingerprints and checks the time. A ticket expires after
   30 minutes. A successful check removes it and marks the email verified
   in one database transaction.
4. The web page for using the ticket still needs to be built. The tests
   call the verification code directly.

## Two fixes in this review

| What could go wrong? | What changed? | What still matters? |
| --- | --- | --- |
| Mailpit held the email locally, but a setting could point the link at another website. Clicking it would send the ticket there. | Local email settings check the complete host name. Only 127.0.0.1, localhost and [::1] are allowed. | Use a trusted local port. The check cannot tell which program is listening there or where it might redirect. |
| Staging is a practice copy of the app. Debug mode could show people detailed error reports there. | EaseHR refuses to start with debug enabled in staging or production. | Set the environment explicitly. The default is development. Keep real HR records out of staging. |

These are configuration risks. We did not inspect live systems or logs, so
we cannot tell whether any real data was exposed.

## What we checked and why

- **Passwords.** [Password helpers](../../src/easehr/modules/authentication/passwords.py)
  use Argon2id with a fresh random salt. Two people choosing the same
  password get different stored hashes. The code limits the work each hash
  can request and runs at most two hash operations at once per limiter.
  That limit cannot replace login rate limits.
- **Separate keys.** The mail worker can issue tickets. The application
  can redeem them. [Database tests](../../tests/test_migrations.py) check
  that each role is denied the other job and the mail worker cannot read
  the underlying tables directly. Protect the worker credentials because
  the worker still handles real addresses and tickets.
- **Resends.** Migration 0004 already enforces a 60-second wait per user.
  A successful resend replaces the old ticket. The wait does not limit
  requests spread across many accounts.
- **Error messages.** SQLAlchemy hides bound values and the local settings
  hide input in displayed validation errors. Other tools such as proxies
  and database servers have their own logs. Check them separately.

## Work to finish before real users

1. **Keep tickets out of logs.** Test the future confirmation page using a
   fake ticket. Check the app, proxy and monitoring logs for that value.
   Avoid consuming a ticket just because an email scanner opened a link.
2. **Limit requests.** Give the same public response for known and unknown
   addresses. Test limits for one account and many accounts.
3. **Protect company boundaries.** Test that a user from one organisation
   cannot read or change another organisation's records. Email verification
   alone must never grant membership. Require MFA for protected access.
4. **Handle failed sends.** A database commit can succeed before email fails.
   A saved delivery job should survive a restart. Test retries, competing
   workers and old links without saving raw tickets in the job.
5. **Review production delivery separately.** Require encrypted transport,
   approved destinations and protected credentials. Keep Mailpit local.

## Repeat the checks

Run from the project root with Python 3.12, uv and Docker Compose installed.

```sh
uv sync --frozen
uv run ruff check .
bash scripts/db_roles.sh test
```

The last command starts disposable PostgreSQL and Mailpit services.
Running pytest on its own can skip those checks. The new tests in
[test_config.py](../../tests/test_config.py) and
[test_local_email.py](../../tests/test_local_email.py) caught three cases
before the fixes — debug in staging and two external link destinations.

After the fixes, all 100 tests passed with PostgreSQL and Mailpit. Ruff
lint passed. No database migration was needed.
