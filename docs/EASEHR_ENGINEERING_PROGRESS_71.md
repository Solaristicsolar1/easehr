# Phase 6.12E.12 — What happened after the agent spoke up?

Suppose two people apply for one job. The agent suggests reading both
applications. HR reads one, drafts an invitation and approves it.
The morning briefing can now show the original suggestion, the approval
and the one application that still needs attention. Restarting the
accounts server keeps this history.

## Try it with fictional applicants

1. Follow the [WSL guide](WSL_LOCAL_TESTING.md) on
   `feat/recruitment-activity` through migration `0062_recruitment_activity`.
   [Enable monitoring](EASEHR_ENGINEERING_PROGRESS_70.md) for your company
   before starting the accounts server. Stay on the activity branch.
2. [Submit two practice applications](EASEHR_ENGINEERING_PROGRESS_63.md)
   for a new job. Wait about 30 seconds for a scan.
3. As the assigned HR reviewer, sign in with a passkey. Open the company,
   then **Agent Activity Centre** and **Open morning briefing**.
   Expand **Why the agent flagged this**. Check that the job title is
   visible and the applicants’ names are absent.
4. Select **Review** beside **Recruitment activity** to jump to
   **Vacancy reviews**. Choose **Open reviews**, open the vacancy and
   select **Review applications**. [Save one review and draft an
   invitation](EASEHR_ENGINEERING_PROGRESS_65.md). Leave it for a scan.
5. Choose **Refresh briefing**. One invitation should need approval.
   This is part of the awaiting HR count. Do not add the two numbers.
   Approve it from the application screen, then refresh the briefing.
   Look for **Invitation approved**. Sending the invitation is a separate
   decision. The activity page cannot send anything.
6. Restart the accounts server with the same settings and reopen the
   briefing. Check that the entries are still there. The view hides when
   you switch tabs or after one minute. Sign in again if your passkey
   session is more than five minutes old.

## How to read the history

- The agent checks the highest priority issue for each vacancy per scan.
  A quick change between scans might never appear. This is a history of
  observed work, not a complete audit of every hiring decision.
- The ten most recent groups show the vacancy, type of work, outcome and
  latest detection time. Totals cover all visible observations. A review
  shows its next saved decision. An interview shows the current schedule
  outcome. The time shown is when the agent noticed the work.
- One application can appear at several stages. Repeating the same scan
  cannot count the same stage twice.
- Only the current assigned HR reviewer with a valid company session can
  see this history for an approved listing. Turning off monitoring hides
  it. Applications older than 90 days drop out. Deleting the application
  removes its observations too.

## Where to look in the code

The [monitor](../src/easehr/modules/organisations/recruitment_monitor.py)
sends the selected step and vacancy references to the
[database](../src/easehr/database/migrations/versions/0062_recruitment_activity.py).
The database checks which applications still match. It stores an internal
application reference, review and schedule versions, a step and a timestamp.
No CV, applicant name, email, private note or invitation text is copied.
The [briefing](../web/src/agent-activity.tsx) receives grouped results.
