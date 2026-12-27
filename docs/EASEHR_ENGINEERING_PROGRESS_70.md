# Phase 6.12E.11 — A recruitment helper that checks for work

Suppose Ada applies while the HR team is asleep. The accounts server sees
that a job has an unread application. When the assigned reviewer opens
the dashboard, the helper suggests reading it against the job requirements.
The reviewer decides what happens next.

## Switch it on in WSL

1. Follow the [WSL guide](WSL_LOCAL_TESTING.md) on
   `feat/recruitment-supervisor` through migration `0061_recruitment_signals`.
   Use fictional applicants and Mailpit. Set up the
   [application key](EASEHR_ENGINEERING_PROGRESS_62.md) on both servers.
   Keep the existing key private. Do not create a replacement.
2. In the accounts terminal, stop the server with Ctrl+C if it is running.
   Keep your other settings. Replace YOUR-COMPANY-ID with the company UUID
   you saved during setup. Keep the quotes and brackets.

   ```bash
   export EASEHR_RECRUITMENT_COMPANIES='["YOUR-COMPANY-ID"]'
   uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
   ```

3. [Submit a practice application](EASEHR_ENGINEERING_PROGRESS_63.md).
   Wait for the next scan, usually about 30 seconds. As the assigned HR
   reviewer, sign in with a passkey and open **Vacancy reviews** then
   **Open reviews**. Choose **Refresh vacancies** if already there.
4. Find **Recruitment agent · HR review required**. Choose **Open vacancy**
   then **Review applications**. Record the review. Return to **All vacancies**.
   When all applications have a review, the suggestion to read them disappears.

To turn this off, run `unset EASEHR_RECRUITMENT_COMPANIES` and restart the
accounts server. An empty list is the default. The shared
`EASEHR_AGENT_PAUSED=true` switch also disables guidance on restart.
A malformed company list disables this helper and logs a warning.

## What the helper knows

The [database](../src/easehr/database/migrations/versions/0061_recruitment_signals.py)
checks enabled companies, the application key tag and active reviewer
assignments. It returns company and vacancy references to the local
[monitor](../src/easehr/modules/organisations/recruitment_monitor.py).
Only four yes-or-no answers enter the [LangGraph supervisor](../src/easehr/modules/organisations/supervisor.py).

| First yes wins | What HR sees |
| --- | --- |
| No reply after 48 hours? | Check delivery before asking for new times. |
| Candidate suggested times? | Check the calendar and choose a time. |
| An invitation draft needs review? | Check the evidence before approving it. |
| An application has no review? | Read it against the job requirements. |

The graph uses fixed rules. No Gemini key is needed. It cannot read CVs,
rank people, contact applicants, approve invitations or book interviews.
HR uses the existing review and confirmation screens. The helper creates
no separate approval ticket.

## What happens if something changes?

The server scans in batches of 100 listings while it runs, even when
the browser is closed. It keeps suggestions in memory. Restarting clears
them until the next scan. The dashboard checks the signed-in reviewer’s
access and compares the four signals again on each load. Changed signals
or results older than 90 seconds hide the suggestion. Refresh the page
to see changes. There is no push notification or permanent activity log.

[Phase 6.12E.12](EASEHR_ENGINEERING_PROGRESS_71.md) adds a separate
database history for observed recruitment work. Live suggestions still expire.
