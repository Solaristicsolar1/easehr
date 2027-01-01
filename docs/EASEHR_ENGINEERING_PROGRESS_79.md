# Register a company with an authenticator

Stop the old launcher with Ctrl+C. Keep your existing accounts and .env files.
From the repository root on WSL, run the following.

```bash
git pull --ff-only origin fix/live-signup
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

Open [EaseHR](http://localhost:8765/) and use fictional details for local tests.
If you have an account already, sign in and choose **Register a company**.
If you previously enrolled a passkey, that account still needs it for sign-in.

1. New owners select **Create a company account**. Use owner@example.com.
2. Verify your email in [Mailpit](http://127.0.0.1:8025/). Scan the authenticator
   QR code, choose a password and enter a six-digit code. Save the recovery kit.
3. Click **Continue**. Wait until the code changes and sign in with the new
   code and password. No Bluetooth connection is needed for these codes.
4. Enter the company and display names. Use the new code sent to
   postmaster@example.com in Mailpit. Complete this within five minutes of
   signing in. If that window closes, sign in again and choose **I already
   have a company code** while the code is valid.
5. Your dashboard shows your own record. To manage staff or invitations,
   use **Account security** to register two device-bound passkeys, then
   sign in with one. Adding a passkey changes your future sign-in method.

Invited employees choose **Join with an invitation**. A company can still
require two device-bound keys for joining. Privileged invitations always
require them. The change in 0065_owner_registration only affects sending
and confirming the code for a new company. The database still checks
the verified email, domain, session age and single-use code. It never
upgrades a sign-in to a privileged session.
