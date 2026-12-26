# Phase 6.12E.6 — Review an application and approve an interview

HR can save a private note, pause a review, draft an invitation and
approve the exact words on screen. **Approval sends no email.** The same
assigned HR reviewer can write and approve the draft. Companies that
need a second approver should wait for that option.

## Try it in WSL

1. Follow [local setup](WSL_LOCAL_TESTING.md) on `feat/interview-review`
   through migration `0056_interview_review`. Use a [fictional application](EASEHR_ENGINEERING_PROGRESS_63.md).
   This works with or without a CV.
2. Sign in with the passkey of the HR member who wrote the vacancy.
   Changes require a sign-in within the last five minutes. In **Vacancy
   reviews**, open **Review versions** and **Review applications**.
3. Read the application. If there is a CV, try [Find CV evidence](EASEHR_ENGINEERING_PROGRESS_64.md)
   and check the original PDF. The agent cannot change the candidate's stage.
4. Choose **Start review**. Write a job-related note such as “Ask which
   inventory reports Ada built.” Leave personal traits and medical details
   out of the note. Choose **On hold** and save. No invitation is available.
5. Choose **Update review**, select **Reviewed** and save. Choose **Draft
   invitation**. Edit the template, check the name and role, then save.
   The private note and invitation are separate.
6. Check the saved invitation. Tick the confirmation box and choose
   **Approve interview**. Refresh applications. The approval stays visible
   and the invitation stays unsent. **Review history** shows up to ten
   recent changes with times and version numbers.
7. To change an approved invitation, choose **Reopen review** and save
   a new review. This retires the earlier approval. Save and approve a
   new draft. Hide applications when you finish.

## Try an old browser tab

Open the same saved draft in two tabs. Edit and save in the first tab.
Try approving the old draft in the second tab. EaseHR should refuse
and close the list. Reopen it to see the latest version. If your sign-in
is too old, sign in again. Unsaved edits may be lost.

## How the safeguards work

- [The screen](../web/src/interview.tsx) uses an editable template.
  There is no model call, email sender or calendar booking in this step.
- [The service](../src/easehr/modules/organisations/interviews.py) encrypts
  notes and invitations. Approval includes a fingerprint of the saved
  draft. It cannot supply replacement text.
- [PostgreSQL](../src/easehr/database/migrations/versions/0056_interview_review.py)
  checks the company, reviewer, passkey session, application and version.
  It handles one change per application at a time. The database keeps
  each change with the reviewer ID and time. Stage and time are visible
  to database administrators. Previous text stays encrypted.
- Closing the application window still allows HR to process existing
  applications. Withdrawing approval makes the job read-only. Access ends
  after 90 days from submission. When [optional cleanup](EASEHR_ENGINEERING_PROGRESS_63.md)
  deletes the application, its reviews are deleted too. This is a practice
  history, not a permanent compliance archive.
