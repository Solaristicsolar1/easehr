# Phase 6.12E.9 — What if an interview time changes?

Imagine Ada has a Friday interview. Her interviewer has to travel.
HR can release Friday and ask Ada for two new times. EaseHR takes
Friday’s reminder off the waiting list. HR still picks the new time.

## Try it with a fictional candidate

1. Follow the [WSL guide](WSL_LOCAL_TESTING.md) through migration
   `0059_interview_followup`. Keep the accounts and careers servers
   running with the same private `EASEHR_APPLICATION_KEY`. Use a fake
   address like `ada@example.com`. Anyone with access to the practice
   inbox can see and use reply codes.
2. [Invite Ada and confirm a time](EASEHR_ENGINEERING_PROGRESS_67.md)
   at least two days away. Stay on the follow-up branch for this exercise.
   As the assigned HR reviewer, use a passkey login less than five minutes old.
3. Wait about 30 seconds. Open [Mailpit](http://127.0.0.1:8025/).
   Check the confirmation in Ada’s time zone and UTC. In **Review applications**,
   choose **Refresh applications** to see delivery status.
4. Choose **Reschedule interview**, then **Confirm new request**.
   This releases the old time immediately, even if delivery later fails.
   On the [reply page](http://127.0.0.1:8001/interviews), check that the old
   code no longer works. Use the new code from Mailpit to suggest two
   times within seven days. HR can also choose **Request new times**
   when neither suggested time works.
5. Confirm one new time. Choose **Cancel interview**, then **Confirm cancellation**.
   Check Mailpit for the cancellation. The latest code now shows the
   cancelled status. Saving a reopened review or withdrawing an application
   can also release a booking, but neither sends this cancellation notice.

## What happens automatically?

- After 48 hours without a reply, HR sees a flag on refresh. HR can request
  new times. No separate alert goes to HR by email.
- New bookings more than 24 hours away get one reminder a day before.
  For bookings over one hour away and at most a day away, it goes out an
  hour before. Closer bookings get only a confirmation. Existing bookings
  from before this upgrade do not gain reminders.
- The accounts server checks the database about every 30 seconds when idle.
  If it stops, messages wait. On restart, it skips outdated messages.
  A message already being sent cannot be recalled.
- **Accepted** means Mailpit took the message. It cannot tell us whether
  Ada read it. A clear failure gets up to three attempts a minute apart.
  **Unknown** means delivery is uncertain. Check Mailpit first. EaseHR
  avoids sending another copy automatically.

## How we protect the candidate

The [database rules](../src/easehr/database/migrations/versions/0059_interview_followup.py)
check the company, reviewer and latest schedule before a change. This
stops an old browser tab from undoing someone’s newer decision.
The [worker](../src/easehr/modules/organisations/interview_notices.py)
uses an encrypted address and, when needed, an encrypted replacement code.
The queue does not need a CV. Only one worker can take each message at a time.

This demo delivers only to local Mailpit using example.com, example.net
or example.org addresses. It does not contact real applicants or update calendars.
