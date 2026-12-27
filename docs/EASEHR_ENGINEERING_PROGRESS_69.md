# Phase 6.12E.10 — What needs my attention in recruitment?

Imagine three people apply. One declines an interview, one is waiting
for Friday’s interview and one has not replied in two days. You should
see **3 applications**, **1 upcoming interview** and **1 overdue reply**.
The person who declined still counts as someone who applied.

## Try it on your computer

1. Use the [WSL setup guide](WSL_LOCAL_TESTING.md) through migration
   `0060_recruitment_summary`. Use fictional people and local Mailpit.
2. Sign in as the assigned HR reviewer with a passkey. Within five minutes,
   open your company, find **Vacancy reviews** and choose **Open reviews**.
   The **Recruitment dashboard** appears above the vacancies.
3. If you have no assigned listings yet, [set up a practice application](EASEHR_ENGINEERING_PROGRESS_62.md).
   Choose **Refresh vacancies**. A new application adds one to both
   **Applications** and **Unreviewed**. The dashboard shows no candidate names.
4. Select **Open vacancy**, then **Review applications**. Save your first
   review. Choose **All vacancies** to reload the numbers. Unreviewed
   should drop by one. The application total stays the same.
5. [Confirm a future interview](EASEHR_ENGINEERING_PROGRESS_67.md).
   Return to **All vacancies**. The next interview shows the job title and
   time in your browser’s time zone. [Cancel it](EASEHR_ENGINEERING_PROGRESS_68.md)
   and reload. That appointment should disappear.

## How to read the numbers

- The top line counts the latest vacancy versions on this page, including
  those waiting for owner approval. Each page holds up to 25 vacancies.
- Application figures cover only approved listings on this page assigned
  to you and applications submitted within the last 90 days.
  **Next vacancies** changes the page. **Refresh vacancies** returns to page one.
- **Needs your attention** puts vacancies with the most overdue replies first.
  A reply becomes overdue after 48 hours. You can also see proposed times,
  interview drafts and applications that have never been reviewed.
- If the AI gave you questions for an unsaved vacancy draft, expand the
  violet heading to read them. They belong to that draft only. The dashboard
  does not send candidate information to a model, rank people or book anything.

## Why the company boundary matters

The [database query](../src/easehr/database/migrations/versions/0060_recruitment_summary.py)
checks the company, HR assignment and passkey session before returning counts
and the nearest upcoming time. It does not read CVs or decrypt private notes.
Even a Root Owner who approves a vacancy does not get the reviewer’s dashboard.
The [screen](../web/src/recruitment.tsx) shows a snapshot. Refresh it after changes.
