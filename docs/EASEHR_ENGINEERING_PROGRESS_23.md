# Phase 6.3 — Create an account and sign in

[Desktop sign-in](screenshots/account-light.jpg) · [Phone sign-in](screenshots/account-mobile.jpg) · [Lost keys](screenshots/account-recovery.jpg)

Ada wants to sign in from a new browser. She needs her password and a
second proof. At first that is a changing number from her authenticator
app. After she registers a passkey, the server requires a passkey.

Use fictional accounts only. This local exercise has no public deployment.
Mailpit catches the messages. Anyone with access to that inbox can see
setup codes, so keep it private.

## Start the account screen

1. Use a current Chromium browser, Node 24, npm, Docker and uv. Set up the
   local database roles and [MFA key](EASEHR_ENGINEERING_PROGRESS_06.md)
   first. Back up the database and protect the original MFA key. Never
   regenerate the key just because sign-in failed.
2. Stop any old practice server on port 8765. From the repository root run

```sh
uv sync --locked
docker compose up -d postgres mailpit
uv run alembic upgrade head
cd web
npm ci --ignore-scripts
npm run build
cd ..
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

3. Open [the account page](http://localhost:8765/). Use that exact
   address. Passkeys check the website name and the server checks the port.
   The [separate preview](EASEHR_ENGINEERING_PROGRESS_22.md) uses
   127.0.0.1 on port 8000. It has no connection to the person's HR records.

## Try registration

1. Select **Create a company account**. Enter a made-up work address. The reply
   stays the same even when the address cannot register.
2. Open [Mailpit](http://127.0.0.1:8025). Paste the 64-character setup
   code into EaseHR within 15 minutes. This code starts a new account.
   The earlier email verification link on port 8000 has a different job.
3. In an authenticator app, scan the QR code or enter the private
   setup key by hand. Finish within 10 minutes. Never share the key or
   include it in a screenshot.
4. Set a unique password of 15–128 characters and enter the six digits
   on your phone. Save all ten backup codes in a
   password manager before leaving. They appear only once. Backup codes
   cannot replace a normal sign-in code.
5. Continue to owner passkey setup. Open **Account security** for the browser list.
   Sign out here or everywhere. Browser names are estimates. Reload to
   refresh the list. [Follow the current onboarding guide](EASEHR_ENGINEERING_PROGRESS_75.md).

## Add a passkey

In **Account security**, select **Add a passkey** and enter your email, a
short name, password and a fresh authenticator code. Register the key
and then prove it works. For another key, use an existing key to approve
the addition. Keep a spare separately. Privileged actions require two
non-syncable keys and fresh proof under the existing policy.

Choose **Passkey** to sign in with the password and registered key.
Selecting **Authenticator** cannot weaken this requirement.

## If a worker loses every key

Use the [supervised recovery guide](EASEHR_ENGINEERING_PROGRESS_11.md)
to check eligibility. This path is for an eligible employee with one
membership who still knows their password. An owner, a privileged worker
or someone who also lost their password needs separate review.

HR and the independent security reviewer still use the existing practice
server. Stop one server before starting the other on port 8765. Use separate
private browser profiles. Keep the same local database and MFA key.
The 24-hour hold still applies. Have the account server ready to restart
immediately after handoff. The worker has at most ten minutes from release.

On the new account screen, choose **Lost your keys?** and enter the case
ID, password and private handoff code. Register and prove two different
non-syncable keys. Sign in again. Recovery never signs the person in.
If the request is unexpected, use **I didn’t request recovery** and contact
security. A disputed account may stay blocked.

## What the browser can ask for

The [local account server](../scripts/serve_accounts.py) accepts JSON
POST requests at `/api/v1/auth/` followed by the names below.

| Operations | What they do |
| --- | --- |
| register, employee, setup, complete | Request a code, start authenticator setup and finish registration |
| codes/replace | Replace an authenticator recovery kit with fresh proof |
| login, login/finish | Start sign-in and finish a passkey challenge when required |
| keys/start, keys/finish | Add a key and verify its proof |
| sessions, logout, logout-all | Check browsers or end sessions |
| recovery/claim, recovery/finish, recovery/dispute | Use or challenge an existing recovery case |

The server checks the local connection, exact host and origin, content
type, size and rate limits. The browser blocks framing and external scripts.
The session lives in a Secure, HttpOnly, SameSite=Strict cookie. Cookies
can cross ports on the same host. Use a trusted machine and avoid unrelated
localhost services. No real company data belongs in the demo.

The client keeps setup material in memory, clears submitted fields and
refuses unexpected response shapes. If a request times out, reload to
check your session before trying again. Never send a secret to support.

## Run the checks

After building the website, run from the repository root

```sh
(cd web && npm test && npm audit)
EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test
```

The [browser tests](../tests/test_account_web.py) use a temporary
PostgreSQL database, captured setup codes and Chromium virtual keys.
They check that early release fails before advancing a test timestamp
to exercise recovery. The app has no control to skip the waiting period.
Try real hardware separately before any rollout.
