# Phase 6.12E.2 — Company careers pages

Think of the review queue as a locked drawer and the careers page as a
noticeboard. Approval leaves the job in the drawer. The Root Owner makes a
second decision to put a copy on the noticeboard.

## Try it in WSL

1. Follow the [WSL guide](WSL_LOCAL_TESTING.md) on `feat/careers-portal`
   through migration `0052_careers`. Keep the accounts app at
   `http://localhost:8765`. Use fictional details only.
2. In another WSL terminal, from the repository root, run this command.

   ```bash
   uv run --locked uvicorn scripts.serve_careers:app --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log
   ```

3. Follow [private vacancy review](EASEHR_ENGINEERING_PROGRESS_60.md).
   HR can start with **Write a vacancy** without a Gemini key.
   The Root Owner checks the details and chooses **Approve privately**.
4. In **Vacancy reviews**, choose **Review versions** if needed. Check
   the title, duties, location, work arrangement and closing date. Choose
   **Publish to careers**. Enter the two-letter country code, for example
   `NG` for Nigeria. For a remote role, this means the country where the
   applicant can live. Only one country is supported per listing.
5. Confirm public display, then choose **Confirm decision**. Select
   **Company careers** for all current openings or **View job** for this
   role. **Copy job link** copies its address. Open that link in a private
   window on the same computer. You don't need an account to read it.
6. Choose **Withdraw approval** and confirm. Reload the old link. It should
   say the listing is unavailable. If it was the last job, the company page
   also becomes unavailable. A new version needs its own approval and link.
7. Press Ctrl+C in the careers terminal to stop the portal.

## What visitors can see

The company name and published fields are public to anyone who can reach
the portal. The company page lists up to 20 jobs per page. A listing closes
at midnight UTC after its closing date. Every request checks the date and
approval, even if the background worker is asleep. Withdrawal stops future
reads. It cannot recall text someone already copied or opened.

The [publication handler](../src/easehr/modules/organisations/vacancies.py)
opens the approved encrypted version and checks the receipt. The browser
cannot replace the job text during publication. PostgreSQL stores a separate
readable copy of the published fields and retains it with the publication
record after expiry or withdrawal. Keep sensitive information out of the
posting. The [careers server](../scripts/serve_careers.py) uses the runtime
database role. It needs no document key or signed-in account. Public URLs
use separate random company and job IDs. The database checks both together.

## Limits of the demo

These links work locally. Sending a loopback address to someone on another
computer points them to their own computer. Keep both servers private until
isolated hosting and a public security review are complete.

Individual job pages include Schema.org JobPosting JSON-LD. Inspect the page
source for `application/ld+json`. The demo tells crawlers not to index these
fictional positions. It cannot accept applications yet. No jobs are submitted
to Google, LinkedIn or any other service. A real listing needs an application
path, public hosting and validation against current search requirements.

**Practice question** — What if someone replaces the company part of the link?
See the [cross-company test](../tests/test_vacancy_review.py). The server
returns the same unavailable response as an unknown or withdrawn job.
