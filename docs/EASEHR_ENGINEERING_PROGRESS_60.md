# Phase 6.12E.1 — Review a vacancy before anyone can publish it

Imagine Green Farm needs a farm supervisor. HR knows what the work involves.
The Root Owner checks the job details and decides whether the company agrees
with them. A private approval is like signing a form before it goes on a
noticeboard. The noticeboard comes in a later phase.

## Try it on WSL without an API key

Use the [WSL guide](WSL_LOCAL_TESTING.md) on `feat/vacancy-review` through
migration `0051_vacancy_review`. Use a practice company, fictional details
and separate HR and Root Owner accounts. The account server needs the
original document key in its private MFA settings. Keep it backed up and
out of chat and Git. No Gemini, R2, email or worker is needed for the
review itself.

1. Sign in as HR with a fresh passkey. Open the company and find
   **Vacancy reviews**. Choose **Write a vacancy**.
2. Try “Farm supervisor” in Kano, on site, with a fixed term. Write a short
   summary and put “Plan shifts.” and “Keep records.” on separate lines.
   Choose a UTC closing date from tomorrow through 365 days from today.
3. Check the details, tick the confirmation and choose **Submit vacancy**.
   Until you submit, leaving the screen clears your edits.
4. Sign in as the Root Owner. Choose **Open reviews** and **Review versions**.
   Read the full text. Choose **Return to HR**, pick a reason and confirm.
5. As HR, reopen the versions. Choose **Revise vacancy**, make the change
   and submit again. Version 1 stays in the history. Version 2 needs its
   own decision.
6. As the owner, review version 2 and choose **Approve privately**, then
   **Confirm decision**. To stop an approved vacancy, choose **Withdraw
   approval** and confirm. HR can then submit another version.

The review list shows 25 jobs at a time. Each job supports up to 25 versions.
A pending vacancy past its closing date can be returned for a new date.
If a request times out, reopen reviews before creating another job. If your
passkey sign-in is more than five minutes old, sign in again.

## Try the agent

With [Gemini drafting](EASEHR_ENGINEERING_PROGRESS_43.md) enabled, HR can
generate a fictional preview and choose **Edit generated draft** under
**Vacancy reviews**. Gemini receives the brief when you choose to generate.
Review every claim and resolve the questions yourself. The questions and
original brief stay out of the saved vacancy. Only submitted fields go
to the owner. Saving or approving does not call Gemini again.

## How the safeguards work

- [The API](../src/easehr/modules/organisations/vacancies.py) accepts a short
  list of fields. It encrypts job text with a key derived for this company
  and purpose. Dates, status, reviewer IDs and reason codes are database
  metadata. Never include candidate information or secrets.
- [PostgreSQL](../src/easehr/database/migrations/versions/0051_vacancy_review.py)
  checks the session, company and current role. HR submits. A separate
  Root Owner decides. Each decision must match the job, version and unique
  receipt. Simultaneous decisions cannot both win.
- A damaged record stops the decision. The app checks the encrypted text
  against the company, job, version, receipt and deadline before committing.
- The agent has no permission to approve, publish, contact candidates or
  make hiring decisions. The public portal and applications are still pending.

**Practice question** — What if the owner left version 1 open in another tab
and HR already submitted version 2? Look for the stale receipt check in
[the tests](../tests/test_vacancy_review.py).
