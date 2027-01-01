# Run recruitment yourself on WSL

For a real model call, follow [the Groq guide](EASEHR_ENGINEERING_PROGRESS_77.md).

Want to skip account setup? Use [temporary practice mode](EASEHR_ENGINEERING_PROGRESS_76.md) instead.

Use this to enter a new job, apply in another window and confirm an
interview. The servers save your changes to PostgreSQL. Nothing is seeded.
Use fictional identities because everyone with access to the local Mailpit
inbox can read every code. Keep all ports on loopback. No external mail,
public job board, Gemini key or R2 bucket is needed.

## 1. Prepare the computer

Use Ubuntu in WSL 2 with Docker Desktop running and Ubuntu integration
enabled. Follow [WSL setup steps 1–3](WSL_LOCAL_TESTING.md) for Linux
Git, Node 24, uv, OpenSSL, curl and Poppler. Stay on the branch containing
this file throughout the older guides. If your working tree is clean,
run these commands from your repository.

```bash
git status --short --branch
git fetch origin
git switch fix/live-signup
git pull --ff-only origin fix/live-signup
uv sync --locked --python 3.12
(cd web && npm ci --ignore-scripts && npm run build)
docker info --format '{{.ServerVersion}}'
ls -la .env* 2>/dev/null
docker ps -a --filter name=easehr
docker volume ls --filter name=easehr
```

If you see previous credentials, containers or a database volume, use
[the existing installation backup steps](WSL_LOCAL_TESTING.md#5-prepare-the-persistent-practice-database).
Keep the original folder, volume and keys. An early installation may lack
the MFA role. Only if both the role and its file have never existed, run
`bash scripts/db_roles.sh mfa` after starting the services. Recover missing
credentials for any existing role before continuing.

For a **brand-new installation only**, with only .env.example and no
previous database, run the following once. Stop on any error.

```bash
umask 077
(set -C; sed "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env.example > .env)
docker compose up -d --wait postgres mailpit
bash scripts/db_roles.sh dev
bash scripts/db_roles.sh mailer
bash scripts/db_roles.sh mfa
```

## 2. Start the live servers

Run the first command only if you have never created an intake key.
Keep the original key for existing applications.

```bash
bash scripts/start_recruitment.sh --create-key
uv run --locked alembic upgrade head
bash scripts/start_recruitment.sh
```

The launcher checks Mailpit, database roles, migration head and both
HTTP routes. Keep this terminal open. If either port is busy, check
`ss -ltnp | grep -E ':(8001|8765) '` and stop your old EaseHR server
before retrying. Use **http://localhost:8765/** exactly. The accounts
server checks that name for passkeys. Use http://127.0.0.1:8025/ for
Mailpit. Port 8000 is a separate sample preview.

## 3. Create the company and assign real permissions

Use three browser profiles and distinct accounts. Each privileged account
needs two registered device-bound passkeys with user verification.
Do not share passkeys, passwords or recovery codes between people.

1. As owner select **Create a company account** using owner@example.com.
   Follow [the owner walkthrough](EASEHR_ENGINEERING_PROGRESS_75.md).
   Verify your email, set up your authenticator and store the recovery kit.
   Sign in with a fresh authenticator code. Existing passkey users must
   use their registered key. Complete registration within five minutes.
2. Enter the company name and your display name. Verify with the code
   sent to postmaster@example.com. Expand **Company ID** on the dashboard.
   Save this UUID for the recruitment launcher. To manage invitations,
   open Account security, enroll two device-bound passkeys and sign in
   with one. Management actions require fresh proof.
3. In **Manage invitations**, add a position. Invite security@example.com
   as an Employee. Approve and send. The reviewer chooses **Join with an
   invitation** in a separate profile, completes setup and accepts the
   original invitation. Register both keys in **Account security** before
   privileged work. Use the same invited route for hr@example.com after
   approval. HR needs two device-bound keys before accepting.
4. A separate trusted operator must complete the
   [one-time first reviewer procedure](EASEHR_ENGINEERING_PROGRESS_15.md#set-up-the-first-reviewer-once).
   Use `docker compose exec postgres psql -X -U easehr_migrator -d easehr`
   and the guide’s prompts after verifying the company, reviewer and
   approval. The reviewer signs in again, proposes an HR invitation,
   the owner approves and HR accepts. Never update roles manually.
5. Stop the launcher with Ctrl+C. Replace YOUR-COMPANY-ID below with
   the actual UUID. This opts that company into local LangGraph scans.

```bash
bash scripts/start_recruitment.sh YOUR-COMPANY-ID
```

## 4. Book an interview

1. **HR** opens **Vacancy reviews → Write a vacancy**. Enter your own
   role, duties and requirements. Choose a future closing date and submit.
2. **Owner** opens **Open reviews → Review versions → Approve privately**.
   Confirm the decision. Select **Publish to careers**, a country code
   and **Accept applications without CVs** for the first run. The default
   closes applications. Confirm and copy the job link.
3. **Candidate** opens the link in a private window on the same computer.
   Use a new address ending in @example.com. Select **Send application code**.
   Get the 24-character code from Mailpit, enter a name and note, consent
   and submit. Keep private codes out of screenshots.
4. **HR** refreshes vacancies and opens **Review versions → Review applications**.
   The new application should be there. Wait about 30 seconds for a scan.
   Open or refresh the **Agent Activity Centre** briefing before saving
   the review. It should flag the application. There is no live push.
5. **HR** starts the review, selects **Reviewed**, saves a note, drafts
   and saves the invitation. Wait for a scan and refresh the briefing
   to see the approval request. Approve the exact text, then separately
   confirm **Send to Mailpit**. Check the invitation excludes private notes.
6. **Candidate** uses the new interview code on
   http://127.0.0.1:8001/interviews. Choose a time zone and two times
   on different days next week. Select **Accept and propose times**.
7. **HR** refreshes applications, chooses a slot and confirms it.
   **Candidate** enters the interview code again and chooses **Check status**.
   Confirm both screens describe the same instant and check the local
   confirmation email. Allow a scan before confirming to capture the
   proposal in the briefing.
8. Stop the launcher and start it again with the same company ID.
   Sign in and verify the booking still exists. Applications are visible
   for up to 90 days. For PDF uploads, first follow the
   [file permission and scanner guide](EASEHR_ENGINEERING_PROGRESS_64.md).

For later runs start Docker Desktop, run
`docker compose up -d --wait postgres mailpit` and restart the launcher
with the company ID. Press Ctrl+C to stop the two web servers and
`docker compose stop` to stop the database and inbox. Preserve the volume.

## Restart local account registration before creating a company

Only use this on your own disposable development data. Stop the launcher
with Ctrl+C and close database clients. The first command below only counts
records. The second deletes all local users, unfinished signups, pending
company requests and linked login credentials. It refuses to proceed if
a company or membership exists. No PostgreSQL roles or schema are removed.

```bash
docker compose up -d --wait postgres mailpit
bash scripts/reset_local_users.sh --check
bash scripts/reset_local_users.sh --delete-users
bash scripts/start_recruitment.sh
```

Look for **Reset committed** and zero remaining users. Before deletion the
script saves a private PostgreSQL archive under ~/easehr-backups and checks
that pg_restore can read it. Protect the archive like a password. Audit
history, rate limits, old Mailpit messages, device credentials and .env.ai
remain. Wait at least a minute after a previous signup attempt if necessary.

Open http://localhost:8765/ in a new private window. Choose **Create a company
account** and use the newest message at http://127.0.0.1:8025/. Set up a new
authenticator entry and save the new recovery codes privately. A saved old
passkey cannot sign in to the new account.
