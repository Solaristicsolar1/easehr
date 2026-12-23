# Phase 6.11F — Repeat a shift without overwriting someone's plans

Ada works from home every Wednesday. HR wants to plan three Wednesdays.
The second one is a company holiday. The preview should look like this.

| Date | Preview | What happens when HR publishes |
| --- | --- | --- |
| First Wednesday | Ready | Save the remote shift |
| Second Wednesday | Skip holiday | Leave the day empty |
| Third Wednesday | Ready | Save the remote shift |

If Ada already has a plan for the third Wednesday, the whole batch stops.
HR can keep that plan and choose a shorter run. If every date is skipped,
there is nothing to publish.

## Try it locally

Use fictional data. Stop older servers and back up your practice database.
From the project folder, run the commands below. Check for migration
`0031_recurring_schedules`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. [Sign in](http://localhost:8765/account) as HR with one of two registered
   device-bound keys. Open [Companies](http://localhost:8765/companies)
   within five minutes. Choose a company and find **Work schedules**.
2. Pick three future Wednesdays. Open **Company holidays**, enter the
   second Wednesday and choose **Check holiday**. Check the company
   and date, then choose **Set company holiday**. This affects everyone
   in that company, even if you had one employee selected.
3. Select Ada. Choose the first Wednesday under **Seven days starting**.
   Press **View schedule** and then **Plan** for that day.
4. Choose **Remote**, enter `Africa/Lagos`, set the hours and select
   three weeks under **Repeat weekly**. The first date counts as week one.
5. Select **Preview schedule**. Check all three results. Try editing
   the end time. The old publish button disappears. Preview again and
   choose **Publish 2 dates**.
6. Load the later weeks to check them. Ada can view her own dates.
   To add Tuesday office shifts, repeat the process for Tuesday with a
   [permitted site](EASEHR_ENGINEERING_PROGRESS_33.md) and its time zone.

## What the calendar means

HR can add or remove future scheduling holidays. The cutoff uses today's
UTC date. A scheduling holiday never changes leave balances. The latest
company leave policy can also supply holidays. Removing an HR scheduling
holiday cannot remove a holiday that still comes from that policy.

Work shifts use local calendar dates. A shift ending exactly at midnight
leaves the next day free. A shift ending at 06:00 on a holiday is skipped
in full. A rest day can still be planned on a holiday. A new holiday
flags existing work for HR review on reload. It never silently deletes it.
Removing a holiday does not recreate dates skipped earlier.

## When a preview stops

- **Existing plan or overlapping shift** — Check nearby dates, including
  the previous night. The app keeps the original entry.
- **Approved leave** — Choose another date. The preview omits the category.
- **Check site access or zone** — The worker needs permission through
  the end of each shift. Check the site and its exact time zone.
- **Clock change** — A local time is missing or occurs twice. Pick a
  different time. If the first date is affected, correct the form first.
- **Already started** — Pick a future start date.

The [Python code](../src/easehr/modules/organisations/schedules.py)
calculates each week's local times separately. The [database](../src/easehr/database/migrations/versions/0031_recurring_schedules.py)
checks the proposed dates again when HR publishes. If the preview no
longer matches, reload and preview again. Either every ready date saves
together or none does.

## Limits

One employee, one weekday and one shift or rest day per run, for 2–12
weeks. Published dates are independent entries. Edit or clear each future
date separately. There is no automatic extension or series-wide undo.
HR still has company-wide access. Automatic clock-ins, split shifts,
partial leave and official-duty exceptions remain future work.

Run `(cd web && npm test)` and, after a web build,
`EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`.
