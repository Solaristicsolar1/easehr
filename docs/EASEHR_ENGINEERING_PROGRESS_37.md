# Phase 6.11G — Official duties

Ada normally works in Ikeja from 09:00 to 17:00. Her manager sends her
to training from 08:00 to 11:00. HR approves it. Her schedule still
shows the eight-hour shift. It also shows **Approved duty** from 09:00
to 11:00, the part that overlaps. The full training period stays in
**Official duties**. The extra hour before work needs separate review.

Approval explains where Ada is expected to be. Someone still needs to
check the register to know whether she went. EaseHR does not yet verify
evidence, record clock-ins, mark absences or change pay.

## Try it locally

Use fictional accounts. Stop older servers and back up the practice
database. From the project folder run these commands. Look for
`0032_official_duties` in the migration check.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. [Sign in](http://localhost:8765/account) and open
   [Companies](http://localhost:8765/companies) within five minutes.
   Choose the same company for each role. Use different browser profiles.
   HR and managers must sign in with one of two registered device-bound keys.
2. As HR, [plan a shift](EASEHR_ENGINEERING_PROGRESS_35.md) for Ada
   on a future working day. Use 09:00 to 17:00 in Africa/Lagos.
3. As Ada, open **Official duties**, **View duties**, then **New duty request**.
   Choose training, off site, the same date in both boxes, 08:00 to
   11:00 and Africa/Lagos. Choose **Attendance register** and send it.
   A direct manager can also propose a duty for Ada. Submit only once.
4. As HR, choose Ada by name and ID under **Official duties** and select
   **View duties**. Check the instructions independently. Approve or
   reject and confirm. HR must open each employee's list to review it.
5. As Ada, reload the duties and schedule. Check the times and the
   message that attendance remains unverified. HR can cancel an approved
   duty before it starts. The requester can withdraw a pending request.

## Other examples

- **Company errand** — Enter the exact time away. If a manager gave
  verbal instructions yesterday, the employee can request confirmation
  today. The request is marked as submitted after the start.
- **Business trip** — Enter both dates, including the correct end date
  for overnight travel. Use one time zone for both ends.
- **Temporary assignment** — Choose remote or off site. This never
  grants access to a building or adds a branch permission.

## Safeguards and limits

- One person and one continuous period per request. The start may be
  up to seven days ago. The duration is at most 31 days of elapsed time.
  These are initial demo limits. Use separate requests for separate blocks.
- Approved leave, holidays and planned rest days block overlapping duties.
  If a trip spans a rest day, split the working periods. A new conflict
  after approval shows a warning on reload. The original leave stays intact.
- Only the employee, their direct manager and company HR can read current
  duties. A change to employment or manager can retire earlier requests
  from this view. Review and resubmit future plans after a transfer.
- The picker uses the first 100 visible directory entries. The list
  shows up to 100 records per employee with pending requests first.
  Pending and unfinished approved duties together are limited to 100.
- The expected evidence is a label. No upload, address, GPS reading or
  travel itinerary is required. Evidence review, group duties, alerts,
  separate travel time and corrections after work starts remain open.

See the [input checks](../src/easehr/modules/organisations/duties.py),
[database rules](../src/easehr/database/migrations/versions/0032_official_duties.py)
and [dashboard](../web/src/duties.tsx). Run `(cd web && npm test)` and
`EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test` after building the site.
