# Phase 6.11J — Approve an attendance key

Imagine Ada has two keys. She takes the blue one to work and keeps
the green one somewhere safe. Both can sign her in. She asks her
company to approve the blue one for attendance.

When she signs in with the green one, EaseHR says **You signed in
with a different key**. She can still use it to report the blue one
lost. She cannot quietly make the green one the approved key. HR must
check her identity and approve a new request.

**For practice with fictional accounts only.** This step records which
passkey a company approved. Clock-in, clock-out and GPS collection are
still off. A key can travel with someone. Its signature cannot tell us
who carried it or where they stood.

## Try it on your computer

Stop older servers and back up your practice database. From the project
folder run these commands. Look for `0035_attendance_keys`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. Use separate browser profiles for Ada and HR. Follow the
   [passkey guide](EASEHR_ENGINEERING_PROGRESS_07.md) to register two
   device-bound passkeys per account. Keep the spare on another device.
   A synced passkey cannot be the attendance key.
2. The owner [enables attendance](EASEHR_ENGINEERING_PROGRESS_31.md).
   HR assigns Ada a current work arrangement. Employees marked exempt
   do not need an attendance key.
3. [Sign in](http://localhost:8765/account) as Ada using the blue key.
   Within five minutes open [Companies](http://localhost:8765/companies),
   pick the company, choose **View attendance setup**, expand
   **Attendance key** and select **Check key status**.
4. Choose **Request approval for this sign-in key**. Show the 12-character
   reference to HR in person or through an agreed private channel.
   Never send your password, sign-in code or recovery codes.
5. HR signs in, opens the same company and attendance setup, selects
   Ada under **Employee record** and checks the key status. Confirm
   Ada's identity independently, for example by calling back on a known
   number. Enter the reference and select **Approve attendance key**.
6. Ada selects **Refresh key status**. If either sign-in is over five
   minutes old, sign in again. The request lasts 15 minutes. After
   expiry, request a fresh reference. An old reference cannot approve
   the replacement.

## If a key goes missing

1. Contact security immediately. Use the spare to sign in on a safe
   computer, or have HR open your record. Choose **Revoke attendance
   key** and then **Confirm revocation**. This blocks the credential
   for this company membership. Repeat for other employers as needed.
2. Also [remove the missing passkey from the account](EASEHR_ENGINEERING_PROGRESS_07.md).
   Attendance revocation alone leaves sign-in access intact. Removing
   the account key ends existing sessions. Check for unexpected activity.
3. Register a replacement so you have two device-bound keys again.
   Sign in with the key you want approved and repeat the HR check.
4. If both keys are lost, contact security for [supervised account
   recovery](EASEHR_ENGINEERING_PROGRESS_11.md). That demo has eligibility
   limits. HR approval of an attendance key cannot unlock an account.
   Arrange a supervised way to report work while access is restored.

## How to read the code

- [Passkey verification](../src/easehr/modules/authentication/passkeys.py)
  checks the signature. [Sessions](../src/easehr/modules/authentication/sessions.py)
  remember the internal ID of the key that passed.
- [The request rules](../src/easehr/modules/organisations/attendance_keys.py)
  reject extra fields. The browser cannot choose a different key ID.
- [The database rules](../src/easehr/database/migrations/versions/0035_attendance_keys.py)
  check the company, job, key and latest decision. Each change adds
  a row to the history. An old screen cannot overwrite a newer decision.
- [The screen](../web/src/attendance-key.tsx) shows the reference only to
  the employee signed in with the requested key. HR has to obtain it
  from the employee. See the [tests](../tests/test_attendance_keys.py)
  for examples of requests the server refuses.
