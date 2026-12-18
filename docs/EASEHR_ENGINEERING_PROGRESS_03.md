# EaseHR engineering progress through Phase 5.3B.3

This handover updates the [previous milestone report](EASEHR_ENGINEERING_PROGRESS_02.md).
The current milestone covers local verification email delivery. Public registration
and confirmation endpoints are still pending.

## What works today

| Milestone | Implementation |
| --- | --- |
| Backend foundation | Python 3.12, FastAPI, async SQLAlchemy, PostgreSQL 16 and Alembic. Migrations 0001 and 0002 create organisations and global users. |
| Credentials | Migration 0003 adds password credentials. Authentication helpers hash and verify passwords with Argon2id. |
| Email ownership | Migration 0004 adds token issuance, expiration, invalidation and single-use consumption. |
| Mailer permissions | Migration 0005 grants the dedicated mailer role permission to call the issuance function. Create the role before upgrading to this revision. |
| Local delivery | Docker Compose runs Mailpit on loopback. Development uses SMTP port 1025 and the inbox at http://127.0.0.1:8025. |
| Verification templates | The sender validates one recipient and builds a multipart message with plain text and HTML. Both versions use the same configured confirmation URL and token. |

## How verification works

1. A trusted caller passes a user ID to [deliver_verification](../src/easehr/modules/authentication/delivery.py).
   [Token issuance](../src/easehr/modules/authentication/email_verification.py)
   generates 32 random bytes and sends a SHA-256 digest to PostgreSQL.
   Disabled, missing or already verified users receive no message.
2. PostgreSQL stores one active proof per user. A new issuance replaces the
   previous proof. The link expires 30 minutes after issuance.
3. The transaction commits before the SMTP call. The [message builder](../src/easehr/integrations/email/smtp.py)
   encodes the token as a query parameter. The [templates](../src/easehr/integrations/email/templates.py)
   escape the HTML link and keep the token out of headers.
4. The consumption function checks the proof and expiry, removes the proof
   and marks the user verified in the same transaction. Email changes and
   account disabling invalidate outstanding proofs.

Treat the Mailpit inbox as sensitive. Use synthetic identities. Keep raw tokens,
message bodies and full verification URLs out of logs and error reports.
The SMTP transport accepts only loopback connections in development or testing.
Configure the confirmation URL for a trusted application host.

## Reproduce the checks

From the repository root with Python 3.12, uv and Docker Compose available, run

```sh
uv sync --frozen
uv run ruff check .
bash scripts/db_roles.sh test
```

The isolated suite uses PostgreSQL on port 55432 and Mailpit on ports 11025
and 18025. The script generates temporary credentials, prepares database roles,
runs pytest and removes the test containers on exit. Running pytest alone can
skip integration checks.

The verification run passed all 92 tests with no skips. Coverage includes
migration consistency, database privileges, token lifecycle, recipient and
header injection rejection, MIME serialization and delivery of both message
formats to Mailpit. Ruff lint passed. No schema change was needed for templates.

## Next milestone — durable delivery

A crash or SMTP failure after commit can leave an active proof without a
delivered message. Phase 5.3B.4 should persist delivery requests alongside
the business transaction and let a worker claim and retry them. Define how
retries affect earlier links before implementing the worker. Keep plaintext
tokens out of the outbox and test rollback, worker crashes, concurrent claims,
duplicate sends and retry limits.

Production SMTP with TLS, public authentication endpoints, MFA, organisation
onboarding and tenant-specific access controls remain open work.
