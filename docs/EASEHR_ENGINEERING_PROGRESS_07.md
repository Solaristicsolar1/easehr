# Phase 5.4B–E — Passkeys and security keys

**Use test accounts only.** This local tool checks an identity and manages
credentials. Device checks grant no company permissions. To open a session,
use the separate [sign-in page](EASEHR_ENGINEERING_PROGRESS_08.md).

Imagine you have a stamp that works only for one website. EaseHR sends a
new piece of paper each time. Your device checks the website, asks for a
PIN or biometric, then stamps the paper. EaseHR keeps the public information
it needs to check the stamp. The private signing key stays with your
authenticator or its sync provider. EaseHR never receives a fingerprint,
face image or device PIN.

## Choose your keys before you start

| Choice | What to expect |
| --- | --- |
| Authenticator codes | Google Authenticator and similar apps generate six digits. Set this up first for an existing test account. Codes can be phished. |
| Synced passkey | Convenient across devices. Protect the sync account and its recovery methods. Two copies of one synced passkey count as one credential. |
| Device-bound key | Use a FIDO2 security key with a PIN or local biometric verification. A touch-only key without user verification cannot complete this flow. |

**Have a backup device ready.** After the first passkey is confirmed,
the old authenticator and recovery codes cannot sign in or replace a
device. Store a second key separately. If every passkey is lost, stop and
follow the [lost device guide](EASEHR_ENGINEERING_PROGRESS_09.md). There is no email reset or admin override.
Do not delete database records to regain access.

## Try it on your computer

1. Follow the [authenticator guide](EASEHR_ENGINEERING_PROGRESS_06.md) through
   the first TOTP setup. Use a verified fake account with a password.
   Back up the database and its separate encryption key. Reuse the existing
   MFA role and key. Never post the key or a QR code in a support ticket.
2. Run the following on the same computer as the browser.

```sh
uv sync --locked
docker compose up -d postgres mailpit
uv run alembic upgrade head
uv run uvicorn easehr.modules.authentication.passkey_app:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

3. Open **http://localhost:8765** in a current browser. The exact name and
   port matter. Do not use a public preview, port forward or another host.
   Use a dedicated browser profile and a trusted machine. Other local
   services can share the localhost relying party name.
4. Enter the test user ID, password, a name like "Blue USB key" and a
   fresh authenticator number. Click **Continue**. Use the device once
   to create the key, then again to prove it works. Wait for success.
5. Add your spare next. Leave the six-digit field blank. Approve with the
   first key, then create and confirm the spare. Use **Verify and list keys**
   to try the spare. A manager can sync a credential onto several devices,
   so use an independent backup.
6. To rename or remove a key, copy its key ID from the verified list and
   choose the action. Approve removal with a different registered key.
   The final key cannot be removed. Removal stops EaseHR accepting that
   credential. Delete the device's local copy separately.
7. Check the security alerts in Mailpit at http://127.0.0.1:8025.
   Stop the local server with Ctrl+C.

If the browser times out, start over. An unfinished credential can appear
in your password manager. Check the verified list before removing any
local copy. The test app needs a browser with WebAuthn JSON support.

## Security decisions

- The [browser app](../src/easehr/modules/authentication/passkey_app.py) runs
  separately from the public API. It accepts only local connections with
  the expected host. POSTs require the exact origin and JSON. A restrictive
  content policy blocks framing, external scripts and external connections.
- The [service](../src/easehr/modules/authentication/passkeys.py) checks a
  fresh password for every operation. First setup also requires a live TOTP.
  After that an existing passkey must approve every change. A copied
  password and a backup code cannot add a key.
- The service requires user verification, checks the signed challenge,
  origin, relying party, account and credential, and checks signature
  counters where supported. Some authenticators always return zero.
  Each operation lasts three minutes total. Each step rotates the random
  ticket and challenge. PostgreSQL locks the account before consuming the
  ticket. Replaying a response cannot complete the same step twice.
- Migration 0009 restricts both tables to the MFA service and database owner.
  Account, password and active-factor changes invalidate pending operations.
  A downgrade refuses to drop enrolled keys. Expired challenges stop working
  but may stay until the next operation for that account.
- Up to ten credentials per account. The existing five starts per five
  minutes are shared with TOTP setup and checks. The local app also limits
  POSTs to 60 per minute across the loopback service. Wait for the limit
  to reset after repeated attempts.
- Audit events and local security emails cover additions, renames and
  removals. Alerts are best effort. A notification failure does not roll
  back a committed change.

## What still needs review before live use

A trusted backend can request `require_bound_pair=True` on verification.
This requires two non-syncable credential records and a signature from
one of them. The server must select this policy for sensitive operations.
The setting is absent from browser input. The [company directory](EASEHR_ENGINEERING_PROGRESS_10.md)
requires this level of sign-in to see other people.

The backup flag cannot prove two physical devices, a manufacturer or
hardware protection. For managed hardware, review device attestation,
approved models and revocation before rollout. Plan identity-checked
recovery for total key loss. Bind keys to the real HTTPS domain at
enrolment. Localhost credentials cannot be moved to that domain.
Require fresh checks for privileged actions, revoke affected sessions
and review origin, proxy, access and audit policies before public use.

## Repeat the tests

Install Chrome or Chromium, or run `uv run playwright install chromium`.
Then run `bash scripts/db_roles.sh test`. The [browser tests](../tests/test_passkeys.py)
use virtual CTAP2 authenticators, an isolated database and simulated browser
network requests to the actual FastAPI handlers. Keep a manual device test
on the release checklist for each supported browser and hardware model.
