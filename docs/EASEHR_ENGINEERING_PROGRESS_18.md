# Phase 5.11 — Request time off

Ada wants next week off. Green Farm works Monday through Friday.
Tuesday is a public holiday. Ada picks Monday through Sunday. EaseHR
counts **four working days**. It skips Tuesday, Saturday and Sunday.

If Ada has ten days left, she can now request six more. The four days
are on hold. When Ben approves them, they move from pending to approved.
Ada still has six days left. If Ben rejects the request instead, she
gets all four days back.

**Local practice only. Use made-up dates and accounts.** No country’s
leave rules or public holidays are built in. Do not enter health details.

## Set up a practice company

1. Follow the [company guide](EASEHR_ENGINEERING_PROGRESS_14.md) and
   [reviewer guide](EASEHR_ENGINEERING_PROGRESS_15.md). Create a manager
   called Ben and an employee called Ada in Green Farm. Have HR assign
   Ben as Ada’s manager under [Employee records](EASEHR_ENGINEERING_PROGRESS_16.md).
2. Stop older servers. Back up the database. Run `uv sync --locked`,
   start local PostgreSQL and Mailpit, and run `uv run alembic upgrade head`.
   Migration 0020 adds the leave tables. A downgrade is blocked to keep
   the policy and decision history.
3. Start the local server from the repository root.

```sh
uv run uvicorn easehr.modules.authentication.passkey_app:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

4. [Sign in](http://localhost:8765/login) and choose **Leave requests
   and balances**. Use separate browser profiles for the owner, Ada
   and Ben. Sign in again after five minutes. Owners and managers must
   sign in with one of two registered non-syncable keys.

## Walk through one request

| Person | What to do |
| --- | --- |
| Root Owner | Open [Leave](http://localhost:8765/leave). Check the company ID and year. Enter whole days for annual, sick and parental leave. Pick working days. Add each holiday on its own line in YYYY-MM-DD format. Choose **Save policy**. |
| Ada | Choose the same company and year. Pick the leave type and dates. Check the estimated days. Choose **Submit request**. Check the pending balance. |
| Ben | Check **Direct report requests**. Match the employee’s name and the first eight characters of their company membership ID. Check the dates and working days. Choose **Approve** or **Reject**. |
| Ada | Choose **Refresh**. Check the decision, time and remaining balance. Use **Withdraw** to cancel a pending request before Ben acts. |

The owner sets one calendar for the company per year. Set zero days
to disable a leave type. The owner can change a policy, but cannot cut
an allowance below days already approved or on hold for anyone. A new
calendar applies to new requests. Old requests keep their original
working-day count and policy version. Refresh after a policy change.

## What happens when something changes?

- A request includes both dates. Even one shared date blocks a second
  request across all leave types while the first is pending or approved.
  A range with no working days is refused.
- Requests can start today or later. The manager must act by the end
  of the first day in UTC. After that, an unanswered request shows as
  expired and releases the reserved days.
- If HR changes Ada’s manager or suspends Ada, her open requests are
  cancelled. They cannot be revived by putting Ben back in charge.
  Approved leave stays on record. Ada can submit a new request once
  eligible again.
- The app shows last year, this year and next year. Last year is
  read-only. Split a request crossing December 31 into two requests.
  Each part needs its own approval. No days carry over automatically.
- Refresh before retrying a failed action. Check the company, sign-in
  time, policy, assigned manager, dates and remaining days. Each employee
  can submit up to 30 successful requests per company per 24-hour window.

## Security review

The database calculates the days and checks company membership. The
employee cannot supply a different employee ID, manager or day count.
Only the assigned manager can decide. If two people press a button at
the same time, only one decision can succeed. The database keeps the
requester, original manager, policy version, dates and outcome. A human
decision also stores the person who acted and the time.

Ben sees dates and working days for current direct reports. The app
hides leave types and balances from him. Owners see the policy without
individual requests. HR assigns managers but cannot approve requests.
A database operator can still read leave types. People may infer private
information from dates or from an allowance reduction being refused.

Run `bash scripts/db_roles.sh test` to check the database and mobile
browser flow. Tests cover calendar changes, holidays, overlapping dates,
double clicks, competing decisions, suspended access and old sign-ins.

## Before using real employee data

This first version handles whole-day requests by ordinary employees.
It does not handle requests from managers or other privileged staff,
retroactive sick leave, changes to approved leave, partial days, accrual,
carryover or substitute approvers. It does not notify managers. Check
the page for requests. Before launch, HR and legal staff must review
local rules, time zones, protected leave and corrections. Security must
review access to leave types, independent audit storage, retention and
alerts for suspicious changes to managers or allowances.

## Upgrade check

We applied migration 0020 to a separate PostgreSQL 16 database with
existing memberships. We set the database session to a different time
zone and added an unanswered request that started yesterday in UTC.
EaseHR marked it expired, showed all ten days available again and
refused a late approval.
