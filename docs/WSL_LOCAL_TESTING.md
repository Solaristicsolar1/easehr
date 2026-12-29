# EaseHR on Windows with WSL 2 and uv

Use this guide for the `feat/recruitment-rehearsal` branch through migration
`0064_join_policy`. It assumes Ubuntu on WSL 2 and Bash. Use fictional
data. Once dependencies are installed, local development and ordinary
testing do not require Codex credits, a Gemini key or an R2 account.

**Fastest route:** complete steps 1–4 for the automated tests. You can
do this without setting up a permanent database or buying security keys.
Continue with step 5 to create accounts and click through the app yourself.

For a [ten-step recruitment walkthrough](EASEHR_ENGINEERING_PROGRESS_72.md), run
`bash scripts/rehearse_recruitment.sh` after installing Chromium in step 4.

## 1. Check Windows

In Windows PowerShell run

```powershell
wsl --list --verbose
wsl --update
```

Your Ubuntu distribution should show version 2. If it shows 1, back up
your distro and use `wsl --set-version Ubuntu 2`, replacing Ubuntu with
its exact name. If starting from scratch, use `wsl --install -d Ubuntu`
and follow the restart prompts.

If Docker already works in Ubuntu with Compose v2, keep it. Otherwise
install [Docker Desktop for Windows](https://docs.docker.com/desktop/setup/install/windows-install/).
Start it in Linux container mode, enable the WSL 2 engine and turn on
**Settings → Resources → WSL Integration** for your Ubuntu distro.
Avoid running a second Docker daemon in Ubuntu. Use Windows Chrome or
Edge for the interactive app. Have a TOTP authenticator ready for signup.

## 2. Prepare Ubuntu

Run the remaining shell commands inside WSL, as your regular user.
Use a folder under your Linux home directory, away from OneDrive and
/mnt/c. Use Linux Node, Git and uv. Avoid sudo for npm, uv and the app.

```bash
sudo apt update
sudo apt install -y git curl ca-certificates openssl poppler-utils util-linux
docker info --format '{{.ServerVersion}}'
docker compose version
uv --version
```

If uv is already installed, keep it. If missing, follow the
[official uv instructions](https://docs.astral.sh/uv/getting-started/installation/)
or run

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
source "$HOME/.local/bin/env"
```

Use Node 24 with its bundled npm. If `node -v` already shows v24 and
`command -v node` points inside Linux, skip the installation. With an
existing nvm installation, skip the first two lines below.

```bash
curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh | bash
source "$HOME/.nvm/nvm.sh"
nvm install 24
nvm use 24
node -v
npm -v
command -v node
uv python install 3.12
```

No separate installation of PostgreSQL, Mailpit, Python pip packages,
FastAPI, LangGraph, Next.js, Redis, Celery, pgvector or an AI model is
needed. Docker supplies PostgreSQL 16 with pgvector and Mailpit. The lockfiles supply
the Python and web packages. ClamAV is optional for manual PDF tests.

## 3. Get the right branch

**Existing clone:** open the repository in WSL. Run the following in
its root. If status shows changes, save them on your own branch before
switching. Never commit .env files. If you prefer to leave the clone
untouched, use the separate clone below.

```bash
git status --short --branch
git fetch origin
git switch feat/recruitment-rehearsal
git pull --ff-only origin feat/recruitment-rehearsal
git log -1 --oneline
```

**Separate clone:** choose this instead of the previous block. Private
GitHub access is required. Use your existing GitHub credentials or SSH
key. Never put a token in the URL.

```bash
mkdir -p ~/projects
cd ~/projects
git clone --branch feat/recruitment-rehearsal https://github.com/Solaristicsolar1/easehr.git easehr-practice
cd easehr-practice
```

If you use SSH, replace the HTTPS URL with
`git@github.com:Solaristicsolar1/easehr.git`. A second clone does not
isolate Docker ports or fixed container names. Use the automated test
route first if an older EaseHR database already exists.

From the root of the selected clone run

```bash
git branch --show-current
git merge-base --is-ancestor dcc560a HEAD && echo "Policy lifecycle included"
uv sync --locked --python 3.12
uv run --locked python --version
(cd web && npm ci --ignore-scripts && npm test && npm run build)
```

Expect Python 3.12, 15 web tests and a static export under web/out.
You do not need to activate .venv or run a second Node server.
If uv rejects the lockfile, update uv with its original installer.
The repository CI uses uv 0.13.9. Do not regenerate the lockfile to fix setup.

To try optional local semantic search, run the following once. It downloads
a verified English model of about 30 MB. Keyword search works without it.

```bash
uv run --locked python scripts/install_policy_model.py
```

## 4. Run the tests without keys

Playwright needs Linux browser files even if Windows has Chrome.
The installer may ask for sudo to add Ubuntu system libraries.

```bash
uv run --locked playwright install --with-deps chromium
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "interview_timezone or interview_conflict or interview_mailpit or interview_smtp or interview_review or cv_evidence or candidate_intake or vacancy or agent_tools or agent_activity or contract_reminder_queue or policy_library or policy_supervisor or policy_impact or policy_answers or policy_vectors or policy_passages or eligibility or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```

The real encoder check skips if the model is absent. For the full suite
run the next command separately. It can take several minutes.

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true bash scripts/db_roles.sh test
```

These tests use temporary PostgreSQL and Mailpit containers on ports
55432, 11025 and 18025. Run one suite at a time. The script generates
test passwords and removes its own containers at exit. Password prompts
from psql are normal here. The script supplies the answers. The tests
simulate privileged sessions, AI and storage. They do not create demo
users in your permanent database or prove your own passkeys work.

## 5. Prepare the persistent practice database

First check for an earlier installation without displaying any passwords.

```bash
ls -la .env* 2>/dev/null
docker ps -a --filter name=easehr
docker volume ls --filter name=easehr
```

### A. Existing installation

If you have local data, use the original project directory, Compose
project name, database volume and matching .env files. Keep the private
files backed up securely, especially .env.mfa. The document, policy,
case and account encryption keys cannot be recreated from a Git pull.
If a password or file is missing, recover the original before continuing.
Do not rerun the role setup or reset the volume.

With the original .env and original volume present, start the services
and make a database backup outside Git before migrating.

```bash
docker compose start postgres
umask 077
mkdir -p ~/easehr-backups
backup="$HOME/easehr-backups/easehr-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T postgres pg_dump -U easehr_app -d easehr -Fc > "$backup" &&
  docker compose exec -T postgres pg_restore -l < "$backup" >/dev/null &&
  echo "Backup archive readable"
```

Stop if the backup fails. Keep the matching private files separately
in secure storage. After verifying the backup, switch the PostgreSQL 16
container to the pgvector image with the same existing volume. Enable
the extension once using the database administrator.

```bash
docker compose up -d --wait postgres mailpit
docker compose exec -T postgres psql -X -v ON_ERROR_STOP=1 -U easehr_app -d easehr -c 'CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA public;'
```

Skip B and continue with step 6. If the old container is missing, restore
or back up the existing volume before switching images.

### B. Brand-new installation only

Use this only when no prior EaseHR database, role files or containers
are being reused. If only .env.example exists, that is normal. This
creates .env without showing the randomly generated database password.
Run each command in order and stop if one fails.

```bash
umask 077
(set -C; sed "s/^POSTGRES_PASSWORD=$/POSTGRES_PASSWORD=$(openssl rand -hex 32)/" .env.example > .env)
docker compose up -d --wait postgres mailpit
bash scripts/db_roles.sh dev
bash scripts/db_roles.sh mailer
bash scripts/db_roles.sh mfa
```

These are **one-time** commands. The scripts write .env.runtime,
.env.migrator, .env.mailer and .env.mfa. Keep them private. If a setup
command fails partway, check what exists before trying again.

## 6. Migrate and start the account app

```bash
docker compose ps
uv run --locked python scripts/check_db.py
uv run --locked alembic upgrade head
uv run --locked alembic current
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Expect runtime, migrator and mailer OK, then 0064_join_policy
(head). Leave this terminal open. In Windows Chrome or Edge open

- [Account and signup](http://localhost:8765/)
- [Company dashboard after sign-in](http://localhost:8765/companies)
- [Mailpit test inbox](http://127.0.0.1:8025/)

Use exactly localhost:8765 for accounts. The server rejects a different
host, port or origin. Keep it on loopback. Anyone with access to Mailpit
can see sensitive setup and invitation codes.

## 7. Create your first account

1. Pick **Create a company account**. Use a fictional address such as
   ada@example.com. Do not use postmaster as the applicant.
2. Copy the 64-character setup code from Mailpit within 15 minutes.
3. Add the time-based account to Google Authenticator or another TOTP
   app. Finish setup within 10 minutes. Choose a unique 15–128 character
   password and enter the current six-digit code.
4. Save the ten recovery codes in a password manager.
   Continue to passkey setup. To test a personal sign-in first, choose **Back to sign in** and wait for the next code.
5. Check **Account security** for sessions and sign-out. A welcome page
   is expected. No default admin or sample company is created.

## 8. Test a company and its policies

**Manual company registration requires two separate non-syncable
passkeys.** A phone TOTP code alone cannot meet this requirement.
Do not buy keys just to run the automated tests. If you lack suitable
keys, use step 4 and the separate preview in step 9.

1. Follow [passkey setup](EASEHR_ENGINEERING_PROGRESS_23.md). Register
   two device-bound credentials with user verification. Once passkeys
   are enrolled, use passkey sign-in. Privileged actions need a sign-in
   less than five minutes old. Refreshing the page does not renew it.
2. Use separate browser profiles for the owner, security reviewer,
   HR officer and employee. Give each a different fictional email.
3. As owner, choose **Register a company**. Use Green Farm. Read the
   company code sent to postmaster@example.com in Mailpit and verify it
   within 30 minutes. Save the company ID and employee number.
4. Add a position and invite an employee as explained in the
   [company guide](EASEHR_ENGINEERING_PROGRESS_24.md). Accept in that
   employee's own account. Invite the future security reviewer as an
   ordinary employee first.
5. The first security reviewer needs an independent database operator.
   Follow [the one-time reviewer procedure](EASEHR_ENGINEERING_PROGRESS_15.md).
   The reviewer needs two registered device-bound keys and a fresh
   passkey sign-in. The operator can open a private psql session with
   `docker compose exec postgres psql -X -U easehr_migrator -d easehr`.
   Run the guide's first_reviewer prompts with the checked IDs and email.
   Expect t. The reviewer must sign in again. Do not manually edit roles.
6. The security reviewer proposes the HR invitation, the owner approves
   and the HR account accepts using a fresh strong sign-in.
7. As owner, open **Review file permissions**, enable **Company policies**
   and save. HR submits a fictional policy. The owner approves it. Sign in
   as employee to check the current version. Follow the
   [policy exercise](EASEHR_ENGINEERING_PROGRESS_49.md) and
   [scheduling and restoration exercise](EASEHR_ENGINEERING_PROGRESS_50.md).
   Try [employee eligibility](EASEHR_ENGINEERING_PROGRESS_51.md).
   Then try [policy reviews](EASEHR_ENGINEERING_PROGRESS_52.md).
   Check [reminders and acknowledgements](EASEHR_ENGINEERING_PROGRESS_53.md).
   Try [keyword search and source citations](EASEHR_ENGINEERING_PROGRESS_54.md).
   Start the [local supervisor](EASEHR_ENGINEERING_PROGRESS_58.md) to monitor pending policies.
   Open the [Agent Activity Centre](EASEHR_ENGINEERING_PROGRESS_59.md) for a morning briefing.
   Dates use UTC. Keep the current branch throughout these older guides.

## 9. Explore the rest

- For the sample workspace, start a second WSL terminal in the repo root.
  Run `uv run --locked uvicorn scripts.serve_web:app --host 127.0.0.1 --port 8000 --no-proxy-headers --no-access-log`.
  Open [Preview](http://127.0.0.1:8000/preview) or
  [Readiness](http://127.0.0.1:8000/health/ready). Preview uses sample
  content. Port 8765 is the actual account and company practice app.
- For employee PDFs, run `bash scripts/scan_documents.sh` in a separate
  WSL terminal and wait for a healthy scanner. Use a fictional supported
  PDF up to 2 MiB. See [documents and leave](EASEHR_ENGINEERING_PROGRESS_27.md).
  The scanner and R2 are unnecessary for text policies.
- Try [attendance](EASEHR_ENGINEERING_PROGRESS_31.md),
  [geofences](EASEHR_ENGINEERING_PROGRESS_34.md),
  [schedules](EASEHR_ENGINEERING_PROGRESS_35.md),
  [official duties](EASEHR_ENGINEERING_PROGRESS_37.md) and
  [practice clocking](EASEHR_ENGINEERING_PROGRESS_41.md). Clocking
  requires a separate approved attendance key and a planned shift.
- Try [private vacancy review](EASEHR_ENGINEERING_PROGRESS_60.md) as HR and Root Owner.
  Choose **Write a vacancy** to practice without Gemini.
- Start the [careers portal](EASEHR_ENGINEERING_PROGRESS_61.md) in a separate WSL terminal.
- For applications, read [email verification](EASEHR_ENGINEERING_PROGRESS_63.md) and follow the [candidate practice guide](EASEHR_ENGINEERING_PROGRESS_62.md) before starting either server.
- For CV review, try [Find CV evidence](EASEHR_ENGINEERING_PROGRESS_64.md) with a fictional text PDF.
- [Review an application and approve an interview](EASEHR_ENGINEERING_PROGRESS_65.md) without sending email.
- [Send the approved invitation to local Mailpit](EASEHR_ENGINEERING_PROGRESS_66.md) and check delivery history.
- [Try candidate replies and confirm an interview time](EASEHR_ENGINEERING_PROGRESS_67.md) with a new invitation.
- [Change an interview and check Mailpit reminders](EASEHR_ENGINEERING_PROGRESS_68.md).
- [Check the recruitment dashboard](EASEHR_ENGINEERING_PROGRESS_69.md) as the assigned HR reviewer.
- [Enable recruitment guidance](EASEHR_ENGINEERING_PROGRESS_70.md) before starting the accounts server.
- [Follow a recommendation through approval](EASEHR_ENGINEERING_PROGRESS_71.md) in the morning briefing.
  Run `uv run --locked uvicorn scripts.serve_careers:app --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log`.
  Use **Publish to careers** after approval, then **View job**. The link works locally.
- Live [Gemini drafting](EASEHR_ENGINEERING_PROGRESS_43.md) and
  [private R2 storage](EASEHR_ENGINEERING_PROGRESS_46.md) are optional.
  Keep keys in your own private terminal and check costs first.
  Try [search by meaning](EASEHR_ENGINEERING_PROGRESS_55.md).
  Try [reviewing policy changes](EASEHR_ENGINEERING_PROGRESS_57.md) without an API key.
  For fictional examples only, try [a cited answer with Gemini](EASEHR_ENGINEERING_PROGRESS_56.md).

## 10. Stop, restart and troubleshoot

Stop Uvicorn with Ctrl+C. Use `docker compose stop` to stop services.
Never use `docker compose down -v` on your practice database because it
can erase the volume. Next time, start Docker Desktop, enter the same
folder and run

```bash
docker compose up -d --wait postgres mailpit
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

| Symptom | What to check |
| --- | --- |
| Docker unavailable | Start Desktop, enable Ubuntu integration, reopen WSL and check docker info. |
| Git cannot find the branch | Check access to Solaristicsolar1/easehr and run git fetch origin. |
| Missing web/out or stale UI | Run the web build from step 3, then restart the server. |
| Port busy or container name in use | Check docker ps -a and ss -ltn. Stop the old instance only if you know it is safe. |
| Password authentication failed | Check that the role files match the original volume. Never post their contents. |
| Missing EASEHR_DOCUMENT_KEY | Check the original .env.mfa. Older installations may predate document support. Preserve all existing keys. |
| Browser returns 403 | Use http://localhost:8765/ exactly. Check in WSL with curl -i http://localhost:8765/. If only Windows fails, check WSL localhost forwarding and VPN or proxy settings. |
| Test browser missing | Install Chromium with Playwright inside WSL. A Windows browser alone cannot run Linux tests. |
| Test codes fail | Use a fresh code, check device time and confirm the account and Mailpit message match. |

Do not paste .env contents, cookies, setup codes, recovery codes or
screenshots containing secrets into support chats.
