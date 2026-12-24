# Phase 6.12C.1B — When does a policy change?

Green Farm's current handbook says 15 days of leave. HR submits 20 days
for next month. The owner approves it today. Employees keep reading 15
days until the new rule starts. They see 20 days the next time they open
or refresh the library after the change.

**The library only changes which wording is in force.** Payroll, contracts
and leave balances stay unchanged. Use fictional text in local practice.

## Try this with three people

Back up the local database and keep the original document key. Stop
the previous server and save your work. In the project folder in Bash run

```bash
git fetch origin
git switch feat/policy-lifecycle
git pull --ff-only
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Check for `0042_policy_lifecycle`. Follow the [policy library guide](EASEHR_ENGINEERING_PROGRESS_49.md)
to enable policies and approve version 1. Use separate browser profiles
for HR, the Root Owner and an employee. Sign in again with a passkey
after five minutes. No cloud storage or AI key is needed.

1. **HR** opens **View versions** and chooses **Draft next version**.
   Change 15 days to 20. Pick tomorrow as the start and a later date as
   the expiry. Submit for review.
2. **Root Owner** reads the text and dates, then approves. Version 2
   shows **Scheduled**. The employee should still see version 1.
3. **Root Owner** can choose **Cancel schedule** before the start.
   Check that version 1 keeps its original expiry and version 2 remains
   in history as cancelled.
4. To try a change immediately, **HR** submits a new version without
   dates. After the owner approves it, refresh the employee's library.
5. To undo that change, **HR** opens the version history and chooses
   **Restore version 1**. Review the read-only wording, choose fresh
   dates if needed and submit. A different person must approve it. The
   employee keeps seeing the current wording until then.

## What happens in unusual cases?

| Situation | Result |
| --- | --- |
| No start date, or approval on the start date | Starts when approved. No backdating. |
| Start date passed before review | Return it to HR and submit a new version with fresh dates. |
| Start 1 June, expiry 5 June | Applies from 00:00 UTC on 1 June through 4 June if approved in advance. |
| A temporary replacement expires | No current version. An older rule never comes back by itself. |
| The current rule expires before its successor starts | The gap has no current policy. Check dates before approval. |
| HR needs to change an approved schedule | The owner cancels it first. HR submits another version. |
| The owner withdraws the current rule | It stops immediately. A scheduled successor keeps its start date unless cancelled separately. |
| The app was offline at midnight | PostgreSQL applies the dates on the next request. No timer or worker needs to be awake. |
| Two people act from old tabs | The server checks the version and status again. Refresh after a rejected change. |
| The company disables the library | Access stops. Dates keep passing while the library is off. |

The first release uses UTC for every company and allows one pending or
scheduled change per policy. For example, midnight UTC is 1 am in Lagos.
A browser already displaying a policy keeps the loaded copy until refreshed.
Replace, withdraw and expire affect future access. They cannot recall copies.

## How it works

The [database](../src/easehr/database/migrations/versions/0042_policy_lifecycle.py)
sets matching start and end times on file permissions. The stored approval
records a decision. Use `public.policy_state` and the live file access check
to tell whether a version is current. Checking the stored approval alone
could expose a future or expired rule. The [API](../src/easehr/modules/organisations/policies.py)
binds requested dates and the restoration source to the encrypted wording.
A restore copies an authenticated replaced, expired or withdrawn version
from the same policy. Previous dates are never copied.

The [tests](../tests/test_policy_library.py) check the instant before a
change, the change itself and expiry without changing the system clock.
After building the web app, run the disposable database and mobile tests.

```bash
EASEHR_TEST_WEB=1 PYTEST_ADDOPTS='-k "policy_library or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```
