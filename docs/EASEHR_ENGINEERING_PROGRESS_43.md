# Phase 6.12A.2 — Draft a vacancy with Gemini

Imagine a farm needs someone to look after its software. HR knows which
skills matter but has not decided on pay. Gemini can suggest a job
description and ask HR about pay. If it makes up a salary, discard the
draft. Nobody outside the preview can apply for this job.

**Local practice only.** Use the made-up example. A live request sends
your words to Google. Never paste a CV, a real name, a private policy or
a password. The filter catches some obvious mistakes but can miss others.
Check Google's data terms and billing first. Calls can use paid quota.

## 1. Update your local copy

Use Bash in the repository. Save your work, stop the old server and back
up your practice database. For a first install, follow the
[account setup](EASEHR_ENGINEERING_PROGRESS_23.md) and
[company setup](EASEHR_ENGINEERING_PROGRESS_24.md) guides as well.

```bash
git fetch origin
git switch feat/vacancy-draft
git pull --ff-only
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Check for `0037_vacancy_drafts`. Sign in and open
[Companies](http://localhost:8765/companies). Choose a practice company
with an active Root Owner and a separate verified HR member. Expand
**Company ID** and copy the ID. Stop the server with Ctrl+C.

## 2. Enable one company

Use a private terminal on your machine. Keep the key out of chat, Git,
the browser and screen recordings. Choose a [Gemini model](https://ai.google.dev/gemini-api/docs/models)
that supports structured JSON with `responseJsonSchema`. Replace the
model placeholder with its full lowercase ID and the company placeholder
with the ID you copied. Keep the brackets and quotes.

```bash
export EASEHR_ENVIRONMENT=development
export EASEHR_AI_PROVIDER=gemini
export EASEHR_AI_MODEL='gemini-replace-with-model-id'
export EASEHR_AI_DRAFT_COMPANIES='["replace-with-company-id"]'
read -rsp 'Gemini key (hidden) ' EASEHR_GEMINI_API_KEY
echo
export EASEHR_GEMINI_API_KEY
uv run --locked python -m easehr.check_config ai
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

The [settings check](EASEHR_ENGINEERING_PROGRESS_42.md) runs offline.
These AI settings come from the server process. Editing a sample file
does nothing. No company is enabled by default.

## 3. Try the example

1. [Sign in](http://localhost:8765/account) as HR with a passkey after
   setting up both device-bound keys. Finish the test within five minutes
   of signing in. The owner role alone cannot draft.
2. Open **Companies**, select that company and find **Draft a vacancy**.
   Select **Use example**, read the text and tick the confirmation.
3. Select **Generate draft**. This step makes the live request. Look for
   a title, summary, duties, requirements and any questions for HR.
   Check facts and fairness yourself. The model cannot read company policies.
4. Edit the brief or switch companies. The old preview should disappear.
   An unlisted company should be unable to generate a draft.
5. Stop the server with Ctrl+C. Run
   `unset EASEHR_GEMINI_API_KEY EASEHR_AI_DRAFT_COMPANIES` before restarting.

If access fails, check the company ID and sign in again. If you hit the
limit, each HR membership gets three attempts per minute and the whole
company gets 30 per day. Failed model calls count too. If no usable
draft comes back, check model support and quota before retrying.

## What stays private?

EaseHR sends the brief with fixed instructions and a response format.
It does not attach the account, roster or company ID. Google may retain
data under its own terms. Leaving the page cannot recall a sent request.

EaseHR records IDs, times and the result of the attempt in PostgreSQL.
It keeps the words out of that record. If access changes while Gemini
is writing, EaseHR checks again before showing the answer. A result
older than 90 seconds cannot be released. A crash can leave a run
marked as started.

The model has no tools here. It cannot publish, email candidates or
change records. Automated tests simulate Google, including bad replies
and loss of HR access mid-request. Only a live test can confirm that
your chosen model and key work together.
