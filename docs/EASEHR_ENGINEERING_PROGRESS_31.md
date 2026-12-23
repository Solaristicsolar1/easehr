# Phase 6.11A — Set up attendance

Green Farm has two offices. Ada works from home on Mondays and visits
Ikeja on Tuesdays. HR can now record **Hybrid** and pick **Ikeja** as
her main site. The app does not know which days Ada should travel yet.

Every company starts with attendance **Off**. The Root Owner can choose
**Optional** or **Required**. These settings describe the company's plan.
Even **Required** cannot mark Ada absent, change her leave or reduce pay.

## Try it locally

Use fictional people. Back up the practice database and stop older servers.
For a fresh install, follow the [account guide](EASEHR_ENGINEERING_PROGRESS_23.md)
and [company guide](EASEHR_ENGINEERING_PROGRESS_24.md) first.

From the repository root, run these commands.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
```

Look for migration `0026_attendance_setup`. For the office example, use
the [locations guide](EASEHR_ENGINEERING_PROGRESS_19.md) to create branch
`IKJ` and then stop that practice server. Remote work needs no office.

```bash
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. Sign in at [Account](http://localhost:8765/account). Open
   [Companies](http://localhost:8765/companies), choose Green Farm and
   select **View attendance setup**. Repeat with each role in its own
   browser profile. Use a fresh sign-in within five minutes. The owner
   and HR each need to sign in with one of two registered device-bound keys.
2. As Root Owner, choose **Optional** and press **Set attendance to optional**.
3. As HR, select Ada by name and ID. Choose **Hybrid**, enter `IKJ` and
   press **Check site**. Read the office name before saving. On-site
   work also needs a site. Remote, field work and exempt need none.
4. As Ada, check your own arrangement. You cannot edit it.
5. As the owner, change the policy. Reopen Ada's dashboard. **HR review
   needed** means the old choice needs another look. HR can confirm it
   by saving a new assignment. Editing or closing the assigned site
   also triggers review. Turning attendance off hides the arrangement
   and keeps its history.

## How the safety check works

Imagine two HR staff opening the same page. Both read version 3. The
first saves version 4. The second still has version 3, so the database
refuses that save. Reload and read the new choice before trying again.
The company policy and site have version numbers too.

The dashboard sends requests to `POST /api/v1/companies/attendance`.
[The input rules](../src/easehr/modules/organisations/attendance.py)
reject extra fields, including GPS coordinates. [The database function](../src/easehr/database/migrations/versions/0026_attendance_setup.py)
checks roles and saves each change with its author and time. No AI model,
API key or background worker is needed for these decisions.

## Limits and next work

HR currently works across one company at a time. The dashboard picker
uses the first 100 visible directory entries. Only active employee records
can be assigned. Each employee has one current arrangement and at most
one main site. A trusted HR account can still make an incorrect assignment.
We need branch permissions and independent checks for sensitive changes
before relying on these records for real attendance.

Next come location groups and a preview that shows import mistakes before
saving. Schedules, training, errands, clock-in, GPS checks, fingerprint
terminals and disputes remain in the [attendance plan](EASEHR_ATTENDANCE_ARCHITECTURE.md).

## Run the checks

After building the web app, run `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`.
The tests cover changing roles between browser sessions, another company's
ID, invalid sites, old versions and a mobile dashboard.
