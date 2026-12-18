# Phase 5.6C — Security activity and incident review

Ada is using Chrome at work. While that session is active, somebody signs
in to her account using Firefox. EaseHR warns Ada. She may have opened
Firefox herself. If she did not, she should **sign out everywhere**, tell
security through a trusted channel and secure her email and devices.
Signing out alone cannot stop someone who still has her password and key.

**Use fake accounts only.** This is a local exercise. Mailpit catches the
messages on the test computer. It does not contact employees.

## Try it

1. Stop older app and worker processes. With the local database and mail
   roles configured, run `uv run alembic upgrade head` through 0015.
2. Follow the [sign-in guide](EASEHR_ENGINEERING_PROGRESS_08.md). Run
   `uv run python -m easehr.modules.authentication.outbox` in another
   terminal to deliver queued security notices and verification mail.
3. Choose **Security activity** after signing in. You can also open
   **http://localhost:8765/security**. Refresh to check for changes.
   Use **Older activity** to see earlier groups of up to 50 alerts.
4. To try Ada's example, sign in to the same fake account with a second
   browser family before the first session expires. Check the activity
   page and the [local inbox](http://127.0.0.1:8025).
5. For the full exercise, run `bash scripts/db_roles.sh test`. This uses
   temporary accounts, PostgreSQL and Mailpit. It does not need real users.

## Who gets warned?

| What is recorded | Who can see it |
| --- | --- |
| Three recorded password, authenticator or passkey denials in five minutes | The account holder |
| A successful login after at least three such denials in the last five minutes | The account holder |
| A different browser family signs in while another session is active | The account holder |
| An authenticated ownership decision is refused | The account holder |
| An employee recovery request, failed claim, dispute, eligibility change or completion | That company's Root Owner and designated security reviewers |
| An ownership plan, emergency review, change, cancellation or administrator suspension | That company's Root Owner and designated security reviewers |

Each person has a private view. If Ada works at two companies, neither
company gets her personal login history. A browser name is an estimate.
Two laptops using the same browser may look alike. EaseHR does not collect
location or identify the actual person behind a failed attempt.

Repeated private warnings of the same kind and repeated denied claims for
the same case are grouped for five minutes. Existing account and source
limits still apply. Unknown accounts and requests rejected before an event
is recorded do not count. Monitoring starts when the migration runs.

## What a reviewer does

Choose the company and open **History and reference**. Check the case or
plan ID against trusted records. Company access requires a sign-in with
one of two registered non-syncable keys. A regular admin cannot review
incidents. Sign in again if more than five minutes have passed before
changing a status.

1. **Acknowledge** means someone has seen the alert.
2. **Escalate** means it needs urgent attention. This queues another
   notice to the active owner and designated security reviewers. Call
   the incident lead directly for urgent cases.
3. **Resolve** only after investigating an acknowledged or escalated
   incident. The person named as the subject or initiator cannot resolve
   their own event. If nobody independent is available, leave it open
   and follow the company's incident procedure.

**Changing a status only records the review.** To stop an actual request,
use [employee recovery](EASEHR_ENGINEERING_PROGRESS_11.md) or
[company ownership](EASEHR_ENGINEERING_PROGRESS_12.md). Closing an alert
does not cancel a transfer, unlock an account or erase the history.

## Security review and limits

- PostgreSQL records a new row for each change. It rejects edits, deletion
  and truncation of this log. App, MFA and mail roles have no direct table
  access. The database owner can change these protections. Independent
  storage and a tested retention policy are still needed before production.
- The review page uses company and account checks on every request. The
  database stores internal IDs, event kinds, decisions and times. It keeps
  names, passwords, raw browser strings and codes out of the incident log.
- The worker checks recipient eligibility when claiming a notice. Mail
  contains no case ID, company name, password or sign-in link. The separate
  recovery and ownership workflows still send their own case alerts.
- Queued mail can be late or duplicated after a crash. A failed notice
  waits 30 seconds, then longer after each retry. After six attempts it
  stays in the queue for operator review. Check failed deliveries and
  verify the worker is running. The database history remains available
  during a mail outage. No external on-call service is connected.
