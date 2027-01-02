# One founder account, one company

EaseHR now asks for your password and a six-digit code every time you sign in.
Google Authenticator, Microsoft Authenticator and 2FAS can all make these codes.
Use **one** of them. You do not need a Google account, Bluetooth or a USB key.

## Sign in

1. If you already set up an authenticator for EaseHR, keep it. Sign in with
   your existing email and password. Use the current code beside EaseHR.
2. For a new founder, choose **Create a company account**. Verify your email.
   Scan the QR code in your authenticator app. On the same phone, use the
   manual setup option and pick **Time based**.
3. Save the recovery codes in a password manager. Wait for a new code before
   signing in. Each code works only once. Never send anyone your QR code,
   setup secret, password or recovery codes.
4. Choose **Register a company** and verify the company code. The account
   becomes the Root Owner. If you already own a company, open it instead.
   An invited employee should choose **Join with an invitation**.

The same account cannot create a second company. Changing the capitalization
of an email does not create a new account. The server checks your ownership
and the creation history, even if you transfer the first company. It checks
again when you submit the company code. Existing companies are kept.
Different addresses on the same email service can each create a company.
After migration 0069, a member cannot join another company. See the [workspace guide](EASEHR_ENGINEERING_PROGRESS_84.md).

## What the owner can do

Open **Onboarding** to create a position and **Settings** to manage invitations.
Open **Recruitment** to preview a job draft. Select Groq only if your local
launcher has enabled it for this company. Use a fictional brief. HR submits
the vacancy, and the owner reviews and publishes it. Generating a draft never
sends an invitation or posts a job.

Sensitive actions require a sign-in less than five minutes old. If it expires,
sign out and sign in again. Refreshing the page does not renew the security check.
Company permissions and separate approvals still apply. For example, you
cannot approve your own privileged access request or see another company's files.

The practice clock checks a recent sign-in, the assigned shift and the company
attendance rules. Each confirmation expires after 60 seconds and works once.
An app code cannot prove which device you used or where you are. The practice
geofence still uses simulated coordinates. Do not use this clock for payroll.

## Update an existing WSL installation

Stop the launcher with Ctrl+C. Back up PostgreSQL and your existing encryption
keys privately. The migration signs everyone out. It keeps users and companies.

**Before upgrading**, check whether anyone registered only a passkey. Those
accounts have no authenticator secret. Arrange verified re-enrollment before
switching a shared installation. There is no password-only fallback. If you
previously added a passkey after setting up an authenticator, the active
authenticator becomes usable again. Replace any exposed or lost secrets first.

To count affected accounts without displaying names or credentials, start the
existing database and run this check in your private WSL terminal.

```bash
docker compose exec -T postgres psql -X -U easehr_app -d easehr -c "
SELECT count(DISTINCT k.user_id) AS accounts_to_review
FROM public.passkeys k
LEFT JOIN public.mfa_factors f ON f.user_id=k.user_id
WHERE f.active_id IS NULL OR f.phone_blocked;"
```

If the count is above zero, pause a shared rollout and verify access with those
users. Do not delete their records or disable MFA. A password alone cannot
turn a key-only account into an authenticator account.

From the repository folder on the fix/live-signup branch run

```bash
git pull --ff-only origin fix/live-signup
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

Look for **0068_authenticator**. Open http://localhost:8765/ in Windows.
Use http://127.0.0.1:8025/ for local email. For an existing Groq configuration,
start with `bash scripts/start_recruitment.sh --groq COMPANY-UUID` instead.
Replace COMPANY-UUID with the ID in Settings. Keep the API key in your local
.env file. See the [WSL guide](WSL_LOCAL_TESTING.md) for first-time setup.

## Replace an exposed QR code or lost phone on WSL

Use the following command only for your own local development account.
Replace ACCOUNT-UUID with its user ID. Keep your terminal private.

```bash
uv run --locked python -m easehr.modules.authentication.mfa_cli replace ACCOUNT-UUID
```

Enter the password and a current authenticator code or an unused backup code.
Scan the new QR code and confirm the new six digits. Save the new recovery
codes privately and remove the old entry. Using a backup code immediately
blocks the old phone. If setup stops, use another unused recovery code.

## Before a public deployment

The account server still accepts only local development and testing. Keep
Mailpit and the practice launcher private. A production deployment needs
HTTPS, a trusted site origin, real mail delivery, a tested recovery process
for the last owner and a review of credential migration. The supervised
employee replacement service needs two people and a waiting period. It does
not provide a public self-service recovery screen. Authenticator codes can be
phished. Only enter them on the EaseHR site you intended to open.
