# Phase 6.12B.3 — Who can open which file?

Ada works at Green Farm. She can read the staff handbook. Ben reviews
a job application. He can read that applicant's CV only if he is the HR
reviewer assigned to it. Neither permission lets someone search for a
CV through the policy assistant.

This phase adds company settings and permission checks. The team can
save the rules today. Uploads for these three file types, the approval
and consent screens, and AI search are future work. Existing employee
letters, contracts and certificates keep their [current rules](EASEHR_ENGINEERING_PROGRESS_46.md).

## Try the controls

Stop the old server and back up your practice database. Save any local
changes. From the project folder in Bash, run the commands below.

```bash
git fetch origin
git switch feat/file-permissions
git pull --ff-only
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Look for `0040_file_permissions`. No R2 or Gemini key is needed.
Use fictional accounts and the [local company setup](EASEHR_ENGINEERING_PROGRESS_24.md).

1. Sign in as the Root Owner using a passkey after setting up both
   device-bound keys. Open [Companies](http://localhost:8765/companies)
   and choose the practice company within five minutes of signing in.
2. Choose **Review file permissions**. All options start off.
3. Enable **Company policies**. An option for AI search appears. Leave it
   off, choose **Save file permissions** and reload. Check that the
   settings stayed saved. A different company keeps its own choices.
4. Try editing in two tabs. Save the first change. A second save using
   the old version should fail. Reload and review the newer settings.
5. Turning off policies also clears AI search. Turning off photos clears
   directory sharing. Neither action deletes a file.

## How the checks work

| Type | Who can read it when enabled? | Can policy search use it? |
| --- | --- | --- |
| Company policy | Active company members, or only HR if marked HR-only | Only with the extra search setting and the reader's own access |
| Candidate CV | The assigned HR reviewer for that exact application | Never |
| Private photo | The person pictured | Never |
| Directory photo | The person pictured, plus active members if the company allows sharing and the photo has a directory audience | Never |

The Root Owner controls the settings. That role alone gives no access
to CVs, HR-only policies or other people's private photos. Suspension
and changes to a membership can invalidate old reviewer assignments
and photo sharing. Restoring membership alone does not restore those
old permissions.

## For developers

The [company endpoint](../src/easehr/modules/organisations/file_access.py)
accepts `view`, `configure` or `read` at `POST /api/v1/companies/file-access`.
It uses the existing session cookie and matching session header.
PostgreSQL records each settings revision with the owner ID and time.
A successful read check returns only `{"allowed":true}`. It cannot be
used later as a download token. Missing and forbidden files both fail
with the same access response.

The [database rules](../src/easehr/database/migrations/versions/0040_file_permissions.py)
require an approved, unexpired, unrevoked record in the selected company.
Only trusted test fixtures create these records today. Future upload code
must verify the application, reviewer or employee consent before recording
an audience. The browser cannot assign a reviewer or approve a file through
this endpoint.

Before adding RAG, restrict the database search to the reader's permitted
policy versions before ranking any text. Recheck access before sending text
to a model and before showing the answer. The internal
`can_retrieve_policy` check takes the authenticated session and a policy ID.
The current Gemini vacancy draft still receives only the fictional brief.

The [permission tests](../tests/test_file_access.py) use made-up records.
Run them and the mobile screen check against disposable services after
building the web app.

```bash
EASEHR_TEST_WEB=1 PYTEST_ADDOPTS='-k file_access' bash scripts/db_roles.sh test
```
