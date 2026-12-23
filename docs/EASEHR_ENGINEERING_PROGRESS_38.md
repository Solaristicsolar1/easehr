# Phase 6.11H — Take a few hours off

Ada works from 08:00 to 16:00. She needs to leave at noon and return at
14:00. Her shift has 480 minutes. She asks for 120 minutes off. Divide
120 by 480 to get **0.25 of an annual leave day**.

| What happens | Available from a four-day allowance |
| --- | ---: |
| Before Ada asks | 4 days |
| Waiting for her manager | 3.75 days |
| If the manager approves | 3.75 days |
| If the manager rejects instead | 4 days |

Approval moves the reserved time to approved time. It only comes out of
the available balance once. A two-hour request on a four-hour shift uses
half a day. This demo uses the actual length of each shift, including
clock changes. It does not subtract breaks.

## Try it locally

Use fictional accounts. Back up the practice database and stop older
servers. From the project folder run the commands below. Check for
migration `0033_partial_leave`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. Use an employee with a direct manager. The owner must set an
   [annual leave policy](EASEHR_ENGINEERING_PROGRESS_27.md) for that year.
   Ask HR to [plan a shift](EASEHR_ENGINEERING_PROGRESS_35.md) on a future
   working day, for example 08:00 to 16:00 in Africa/Lagos.
2. [Sign in](http://localhost:8765/account) as the employee and open
   [Companies](http://localhost:8765/companies) within five minutes.
   In **My time off**, choose the year the shift starts.
3. Open **Partial-day leave**, then **View partial leave**. Enter the
   shift start date. Choose **Check shift** and check the time zone.
4. Enter 12:00 and 14:00. Select **Request partial leave**. Check the
   new balance. To change a pending request, withdraw it and try again.
5. In another browser profile, sign in as the direct manager with one
   of two registered device-bound keys. Under **Team time off**, choose
   the same year. Open **Partial-day leave**, load the list, check the
   employee and hours, then approve or reject and confirm.
6. Reload the employee's schedule to see approved time off alongside
   the original shift. Reload the company page to refresh the balance.

For a 22:00–02:00 shift, choose the date when the shift begins. To take
23:00–01:00 off, enter the next date as the end date. Use a fresh sign-in
if the five-minute window has passed.

## Safety checks

- Requests must be shorter than one shift. The server checks the shift,
  assigned manager, policy year, time zone and holiday rules. It rejects
  local times that occur twice or do not exist during a clock change.
- Pending and approved requests block overlapping leave and duties.
  An errand may start at 14:00 if the leave ends at 14:00. HR cannot
  replace or clear the reserved shift. A full-day request uses the
  existing UTC calendar rules. Partial leave uses the shift's local year.
- Only the current direct manager can decide before the time off starts.
  An undecided request expires at its start and stops reserving time.
  After a policy change, withdraw and resubmit a pending request.
- The [database rules](../src/easehr/database/migrations/versions/0033_partial_leave.py)
  calculate the charge from the saved shift. The [request validator](../src/easehr/modules/organisations/partial_leave.py)
  rejects extra fields. The browser cannot pick the number of minutes
  to deduct. Balances display up to six decimal places.

## Limits

This first version covers annual leave only. Full-day sick and parental
leave still work separately. The dashboard shows up to 100 partial
requests per year, pending first. A manager cannot undo approval here.
Corrections, partial sick leave, break deductions and automatic alerts
remain open. An approved absence does not prove time worked or change pay.

Run `(cd web && npm test)` and, after building the site,
`EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`.
