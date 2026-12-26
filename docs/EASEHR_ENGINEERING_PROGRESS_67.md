# Phase 6.12E.8 — Reply to an interview and agree on a time

The candidate offers two times. HR picks one. A time is reserved only
after HR confirms it. Interviews last **30 minutes** in this demo.

## Try it on one computer

1. Open the [WSL guide](WSL_LOCAL_TESTING.md) on
   `feat/interview-scheduling` through migration `0058_interview_schedule`.
   Start both servers. Use fictional details only. The shared practice
   inbox lets anyone on the computer see the reply code.
2. [Send a new approved invitation to Mailpit](EASEHR_ENGINEERING_PROGRESS_66.md).
   Older messages have no reply code. Find **EaseHR practice interview
   invitation** in [Mailpit](http://127.0.0.1:8025/). Copy the final
   24 characters on their own line. This is a different code from the
   one used to apply.
3. In a private window open [Interview replies](http://127.0.0.1:8001/interviews).
   Paste the code. Choose your time zone, for example `Africa/Lagos`.
   Try 10 AM tomorrow and 2 PM the next day. Select **Accept and propose
   times**. Keep the code. To decline instead, expand **Unable to attend?**
   and select **Decline invitation**. You can submit only one reply.
4. As the assigned HR reviewer, open **Vacancy reviews**, **Review versions**
   and **Review applications**. Choose **Refresh applications** if the
   inbox was already open. A notice on that page flags pending proposals.
   Each option shows your browser's local time and the candidate's time.
5. Sign in with a passkey again if your sign-in is over five minutes old.
   Select one option and choose **Confirm interview time**. Try a second
   candidate with an overlapping first choice. EaseHR should block the
   overlap and let you choose the other time.
6. Back in the private window, return to the reply page. Enter the same
   code and select **Check status** to see the confirmed time. The page
   reveals no private HR notes or other bookings.

## Rules and limits

- Reply within seven days of Mailpit acceptance. Pick times more than
  15 minutes ahead, within 30 days and at least 30 minutes apart.
  The entire meeting must fit inside the application's 90-day window.
- For clocks that jump forward or back, some local times disappear or
  happen twice. Pick another time when that happens. EaseHR converts
  valid choices to UTC before comparing them.
- An interview from 10 AM to 10:30 AM blocks a 10:15 AM start. A 10:30 AM
  start is fine. Checks cover confirmed EaseHR interviews for this
  reviewer at this company. External calendars and other people's
  calendars are outside the check.
- The reply code is private. Anyone who has it can reply first or check
  status. Only a fingerprint is stored in the application database.
  The seven-day limit applies to replying. Status checks can continue
  while the application and approval remain active. Withdrawal or saving
  a reopened review invalidates the code and releases that booking.
- Notifications appear in the HR inbox on load or refresh. There is no
  automatic email confirmation, meeting link, external calendar event or
  rescheduling flow yet. If neither time works, HR must coordinate
  separately. Reopening a review does not reset delivery limits.

## Where to read the code

- [Careers page](../scripts/careers/page.html) and [server](../scripts/serve_careers.py)
  collect the code in a form. The code stays out of the URL.
- [Interview service](../src/easehr/modules/organisations/interviews.py)
  adds the reply instructions to the email and checks local times.
- [Database rules](../src/easehr/database/migrations/versions/0058_interview_schedule.py)
  tie the reply to an accepted delivery and the exact approval. They
  handle one confirmation per reviewer at a time, even across browser
  tabs. Application deletion also removes the schedule.
- [HR panel](../web/src/interview.tsx) shows proposed times, declined
  invitations and confirmed interviews. The agent cannot book a slot.
