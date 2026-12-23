# Phase 6.11C — Who can see which site?

Ada works at Ikeja and Apapa. Ben is her manager. The owner gives Ben
permission for Ikeja only. HR gives Ada permission for both sites.

| Who opens Site permissions? | What they see |
| --- | --- |
| Ada | Ikeja and Apapa |
| Ben checking Ada | Ikeja only |
| A manager who does not supervise Ada | No access to Ada's site list |
| HR checking Ada | Both sites, with controls to add or remove each |
| Root Owner checking Ben | Ikeja, with controls to change Ben's permission |

If Ben's permission ends on Friday and Ada's on Sunday, Ben sees Friday
as the last shared day. On Saturday he cannot see that site for Ada.
Dates use UTC, including the whole last day. Each permission starts
immediately and lasts up to 365 days including today.

## Try the example

1. Use fictional accounts. Back up the local database and stop older
   servers. Follow the [locations guide](EASEHR_ENGINEERING_PROGRESS_19.md)
   for IKJ and APA. Use a company where Ada reports directly to Ben.
2. Run these commands from the repository root. Check for migration
   `0028_site_access`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

3. [Sign in](http://localhost:8765/account) and select the company on
   [Companies](http://localhost:8765/companies). Use separate browser
   profiles for each role. Open **Site permissions** within five minutes
   of signing in. The owner, HR and manager need to sign in with one of
   two registered device-bound keys.
4. As Root Owner, select Ben and **View site permissions**. Enter IKJ,
   press **Verify site**, check the office name, choose the last day and
   save. Saving the same site again replaces its end date.
5. As HR, select Ada. Repeat for IKJ, then APA.
6. As Ada, check both sites. As Ben, select Ada and check that only IKJ
   appears. Choose **My own sites** to check Ben's own permissions.
7. As Root Owner, select Ben, load his sites, choose **Remove IKJ** and
   confirm. As Ben, reload Ada's permissions. No shared sites should
   appear. Ada still has both sites.

## What protects the list?

The [request rules](../src/easehr/modules/organisations/site_access.py)
check each field. The [database function](../src/easehr/database/migrations/versions/0028_site_access.py)
checks the company, role, manager relationship and active site.
It records each change with the person who made it and the time.
When two people edit the same permission, the older page must reload.

Think of the employee record as a badge. Changing a role, manager or
employment version gives the person a new badge. Old permissions no
longer match. Suspending and restoring a person also requires fresh
grants. Editing a site or closing and reopening it invalidates grants
for that site. Check the details before granting again.

## Limits

- Site permissions are independent of the main work arrangement and
  location groups. Neither automatically grants a site. A worker can
  have a main office and no explicit permissions yet.
- Managers can read shared sites only. Existing directory and leave rules
  stay unchanged. HR still operates across the company. The picker uses
  the first 100 visible directory records.
- Reload for current results. A page already open can show an old list.
  Removing a permission does not erase information someone already saw.
- These records do not unlock doors, track GPS, approve time or change
  pay. Future work includes scheduled start dates, branch-level HR
  restrictions, independent approval and checks at clock-in.

After building the web app run `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`.
The tests cover role changes, expiry, stale edits, site closure, access
across companies and the mobile dashboard.
