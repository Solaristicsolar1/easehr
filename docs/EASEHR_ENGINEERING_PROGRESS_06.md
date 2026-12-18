# Phase 5.4 — Authenticator setup and recovery

**Already added a passkey?** Use the [passkey guide](EASEHR_ENGINEERING_PROGRESS_07.md).
The TOTP instructions below apply only before the first passkey is registered.

Think of a locker that needs two things to open. You remember a password
and your phone shows a changing number. Knowing just the password is not
enough to pass the new verification check.

**Scope.** This is a local command and a backend service for test accounts.
There is no public MFA route, login session or company access grant. The
future login service must require both factors for every interactive role,
including Root Owners. Email confirmation alone cannot sign anyone in.

## Set up a development machine

Use invented data in a private terminal. A QR code is a copy of the key
inside your authenticator. Never display it on a screen share, in a
recorded terminal or in a support ticket.

1. Back up the database. Start with the existing local database and roles
   through migration 0007. The new role must exist before migration 0008.
2. Run these commands from the project root. Run the role script only once.

```sh
uv sync --locked
docker compose up -d postgres mailpit
bash scripts/db_roles.sh mfa
uv run alembic upgrade head
```

The script creates the limited database login easehr_mfa and a private
.env.mfa file with its password and a new 256-bit encryption key. It
refuses to overwrite an existing file. Keep an encrypted backup of that
key separate from the database. Losing the key can lock out enrolled users.
Do not regenerate it to fix a login failure. Do not downgrade 0008 on an
enrolled database. Dropping the tables destroys factors and event history.

3. Use a test user's UUID in place of USER_ID. The account must be active
   with a verified address and a password set at or after verification
   for first setup. Registration and password setup screens are pending.
   If you have no test account, run the disposable suite below instead.

```sh
uv run python -m easehr.modules.authentication.mfa_cli enroll USER_ID
```

4. Enter the password at the hidden prompt. Scan the QR code locally
   and type the six digits within ten minutes. Save the ten backup codes
   in a secure password manager. They are shown once. Clear terminal
   scrollback. Wait for a fresh number before testing verification.

```sh
uv run python -m easehr.modules.authentication.mfa_cli verify USER_ID
```

## Lost phone or new phone?

Run the replacement command. It asks for the password and either a fresh
number from the old phone or one unused 32-character backup code.

```sh
uv run python -m easehr.modules.authentication.mfa_cli replace USER_ID
```

A backup code is spent when replacement starts. It cannot sign you in.
The old phone stays active until you confirm the new one. A successful
switch replaces the old key and all old backup codes. If interrupted,
restart with the old phone or another unused backup code. If both are
lost, stop and escalate privately. There is no email-only reset or
administrator bypass. A reviewed identity recovery process is still needed.

## What keeps this safe?

- The [service](../src/easehr/modules/authentication/mfa.py) checks the
  password and locks the account before changing it. PostgreSQL allows
  five total attempts per user per five minutes, including successful
  steps. Setup uses two. Wait for the window to expire if blocked.
- The authenticator changes every 30 seconds. The server accepts one
  time step on either side to allow small clock differences. It remembers
  the last accepted step, even during setup. A second request cannot
  spend that same step. Keep both clocks synchronised.
- AES-256-GCM locks each phone secret to the user and factor IDs.
  Backup codes contain 128 random bits each. Only their SHA-256
  fingerprints, bound to that user and factor, are saved. Changing
  credentials, email or disabled status cancels unfinished setup.
- The separate MFA role can change factor records and request a password
  hash for an eligible user. Protect this privileged service. The ordinary
  web and mail roles cannot read the MFA tables. The MFA service can add
  events but cannot rewrite them. Events record an ID, account, time and
  outcome. Unknown or blocked attempts get a generic log entry.
- Setup, replacement, recovery and activation send alerts to local Mailpit
  after commit. Check http://127.0.0.1:8025. A mail failure logs a warning
  without the address or code. It does not reverse the change. Alerts
  currently have no durable retry queue.

## How to check and what remains

Run `bash scripts/db_roles.sh test`. The [tests](../tests/test_mfa.py)
create temporary accounts, race requests, reject expired or modified
setup data and check recovery, database access and Mailpit alerts.

Before release, enforce MFA at session issuance, revoke existing sessions
on replacement, add per-source throttling, protect and rotate keys with a
managed key service, and deliver reliable security alerts. A timestamp check
cannot prove who set a password. Registration must bind credential creation
to proof of mailbox ownership. Authenticator numbers can still be phished.
Consider passkeys for high-risk accounts.
