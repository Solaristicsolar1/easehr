# Phase 6.11I — Read the team calendar

Ada plans to work from home from 08:00 until 16:00. Her manager approves
two hours off at noon. Here is what the manager sees for Ada on Tuesday.

| Time in UTC | Plan |
| --- | --- |
| 08:00–12:00 | Remote |
| 12:00–14:00 | On leave |
| 14:00–16:00 | Remote |

No one needs to tell the rest of the team why Ada is away. Only her
direct manager can open this team view. The calendar shows a plan.
We still need separate evidence to say whether Ada actually worked.

## Try it locally

Use fictional people. Back up your practice database and stop the old
server. From the project folder, run the following commands. Look for
`0034_team_calendar` when checking the database version.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. Ask HR to assign an employee to a manager and [plan a remote
   shift](EASEHR_ENGINEERING_PROGRESS_35.md). Use UTC to match the example.
2. Follow the [partial leave guide](EASEHR_ENGINEERING_PROGRESS_38.md)
   to request and approve two hours off.
3. [Sign in](http://localhost:8765/account) as that manager with one of
   the two registered device-bound keys. Within five minutes, open
   [Companies](http://localhost:8765/companies) and pick the company.
4. Find **Team calendar**. Pick the first date and select **View week**.
   Choose a day to see its plans. A night shift can appear on two days.
   24:00 means midnight at the end of that day.
5. **Next reports** opens the next group of up to 20 people. The day
   warnings cover the people on the current page. **Refresh from first
   page** checks permissions again and starts at the first group.

## What if plans disagree?

Imagine HR approves a training session. Later, the manager approves
a full day of leave that covers it. The date gets an **!** and the
affected time says **Review**. Check the original requests with HR.
The calendar cannot change either decision, record an absence or touch pay.

- Approved leave takes priority over duty. Duty takes priority over
  a normal shift. A planned duty during a shift is common.
- A full day of leave overlapping work, a duty during leave or rest,
  and scheduled work or duty touching a holiday need review.
- Pending requests stay off the calendar. **No visible plan** can mean
  a shift is private. Check with the employee before assigning more work.
- An office shift appears only when both people have permission for
  that site. If the employee's grant changes, HR may need to update
  the plan. Site names, addresses and coordinates stay off this screen.

UTC gives everyone the same clock. For example, 08:00 in Lagos appears
as 07:00 UTC. The calendar checks holidays using the shift or duty's
local dates. A warning can cover a whole time block that crosses a
local midnight. Refresh before making a decision. Open pages do not
receive live updates.
