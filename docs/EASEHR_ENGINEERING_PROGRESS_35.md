# Phase 6.11E — Plan a hybrid work week

Ada works in Ikeja on Monday and at home on Tuesday. Her next shift
starts on Wednesday night and finishes on Thursday morning. Friday is
a rest day. HR can now plan these days even if the company has turned
attendance off.

| Start day | Plan | Time in Africa/Lagos |
| --- | --- | --- |
| Monday | On site at IKJ | 09:00–17:00 |
| Tuesday | Remote | 09:00–17:00 |
| Wednesday | Remote night shift | 22:00–06:00 the next day |
| Thursday | No new shift planned | Wednesday's shift finishes at 06:00 |
| Friday | Rest day | Keep the whole local day free |

**Unplanned** means no entry starts that day. A **rest day** reserves the
whole local day. A shift cannot run into a rest day. A night shift appears
once, on the date it starts. Check the previous date for work that carries
into the first morning of a week.

## Try it locally

Use fictional people and a future week. Back up the practice database
and stop older servers. From the project folder run these commands.
Check that the current migration is `0030_work_schedules`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. [Sign in](http://localhost:8765/account) as HR with one of two registered
   device-bound keys. Within five minutes, open [Companies](http://localhost:8765/companies)
   and choose the company. Sign in again if the session is too old.
2. For Monday, [grant Ada access to IKJ](EASEHR_ENGINEERING_PROGRESS_33.md)
   through the end of the shift. To try remote work alone, skip this step.
3. Under **Work schedules**, select Ada by name and ID. Pick a future
   Monday as the first date and press **View schedule**.
4. Select **Plan** beside Monday. Choose **On site**, enter IKJ and use
   the site's exact time zone. Check both times and save.
5. Add Tuesday and Wednesday as remote shifts. Enter 22:00 and 06:00 for
   Wednesday. The earlier end time means the next day. Try adding a shift
   starting at 05:00 on Thursday. The overlap should block the save.
6. Reload and plan Friday as a rest day. Use **Edit** to replace or clear
   a future plan. A shift that has started is locked.
7. Sign in as Ada in another browser profile. Open **My schedule** and
   choose the same week. Ada can read her own plan. Only HR can edit it.

## What the safety checks do

- The [time converter](../src/easehr/modules/organisations/schedules.py)
  uses the selected time zone to find the actual start and finish in UTC.
  For example, 22:00 to 06:00 can last seven or nine hours when clocks
  change. If a chosen time happens twice or never occurs, pick a clear time.
- The [database](../src/easehr/database/migrations/versions/0030_work_schedules.py)
  checks the company, employee, saved version and site permission. If
  another tab saves first, reload before editing. An office shift must
  fit entirely within the site grant, which expires at midnight UTC
  after its last day.
- Approved leave blocks overlapping work. The current leave system uses
  whole UTC dates, including the entire approved date range. Pending
  leave can still be approved later. If that happens, reload to see
  **HR review needed**. The warning hides the reason for leave and never
  changes the balance. Changing employment details, closing a site or
  replacing its grant can also trigger review. HR should check and
  replace or clear affected future plans.

## Limits

This first version supports one entry per employee per local start date.
HR sets dates individually. Recurring templates, split shifts, holiday
rules, partial leave, training and errands are future work. The HR picker
uses the first 100 visible directory records. HR still has company-wide
scope. Plans do not enforce the attendance setup, activate tracking,
prove presence or change pay. No AI model is required.

After building the web app run `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`
and `(cd web && npm test)` to check the backend and dashboard.
