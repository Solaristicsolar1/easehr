# Register a company with your own email

Two people can each use Gmail and run separate companies. Each company gets
its own ID. Knowing a name or sharing an email provider gives you no access.
A personal inbox proves who can read that address. It cannot prove who owns
a business. Check who sent an invitation before accepting it.

## Start over on your WSL computer

Stop the launcher with Ctrl+C and close other database connections. Use the
development database only. From your existing installation, run these steps.

```bash
cd ~/projects/easehr
git switch fix/live-signup
git pull --ff-only origin fix/live-signup
uv sync --locked
docker compose up -d --wait postgres mailpit
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/reset_local_database.sh --check
```

The check only counts records. The next command **deletes all application
records** in the local EaseHR database, including accounts, companies,
applications, bookings and audit history. To keep your data instead, run
`uv run --locked alembic upgrade head` and skip the reset.

```bash
bash scripts/reset_local_database.sh --delete-all
```

The script builds a fresh database, installs vector and applies all migrations.
It saves a private dump in `~/easehr-backups/` and checks that PostgreSQL can
read it before switching databases. Protect this file like a password.
Database roles, environment files, keys, external files, Mailpit messages and
credentials saved on devices stay in place. Old codes cannot open the new
database. This is a fresh start for testing, not a secure erase of backups.

```bash
bash scripts/start_recruitment.sh
```

## Try registration

1. Open [EaseHR](http://localhost:8765/) in a private window. Choose
   **Create a company account**. Use a test address like owner.demo@gmail.com.
2. Open [Mailpit](http://127.0.0.1:8025/) for the newest signup message.
   Local email stays here. Set up a fresh authenticator entry, save your new
   backup codes privately and sign in with the next six-digit code.
3. Choose **Register a company**. Enter the company name and your display name.
   With Gmail, Outlook or Yahoo, just click **Send company code**. The code
   goes to the address you used to sign in. You won’t see an extra question.
   For other addresses, you may see two choices.
   - **Use my personal email** sends the code to your sign-in address.
     This confirms only your email.
   - **Use my company email** sends the code to the company’s email
     administrator. For example, if you signed in as founder@example.com,
     the code goes to postmaster@example.com. This option is selected by default
     when both choices appear.
4. Enter the new company code from Mailpit within five minutes of signing in.
   If you take longer, sign in again and use **I already have a company code**
   before the code expires after 30 minutes.
5. Check that only your company appears. Managing staff still requires two
   device-bound passkeys. For Groq, restart with the new company ID using
   `bash scripts/start_recruitment.sh --groq COMPANY-UUID`.

Migration 0066 leaves existing companies unchanged. A pending shared-domain
request from before the upgrade needs a fresh code. The tests check two
owners with the same provider and company name, swapped codes, and separate
membership lists. A generic access error alone cannot identify the cause.

## Why can I see my name but not open my records?

If you created and verified the company, you are already its **Root Owner**.
The label under the company name confirms this. Your name in the people
list opens your agreement history when allowed. It is not an admin menu.

To manage invitations, choose **Open account security** and then **Add a
passkey**. Register two device-bound passkeys and sign in with one. Return
to your company and select **Manage invitations**. A six-digit code from
Google Authenticator doesn't count as a passkey.

Signing in with an authenticator lets you see your own name. Agreement
history and private documents need an extra check. Register two device-bound
passkeys, then sign in with one and open the record within five minutes.
Your company role still decides whose records you can open.

Previously, clicking your name could ask for agreement history even when
that check was missing. The request failed and the page cleared the company
list. This did not delete the company. The updated page shows the name as
plain text when the sign-in check is missing. If time runs out while you
are on the page, sign in again and reopen the company.

If the company list itself fails, use **Refresh**. If it still fails, open
the browser Network tab, refresh, and check the failed request name and
status number. Keep headers, cookies, codes, and response bodies private.
A database reset is unnecessary for this update.
