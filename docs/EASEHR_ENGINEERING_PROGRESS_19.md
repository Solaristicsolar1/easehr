# Phase 5.12A — Organise company locations

Green Farm has an office in Ikeja and a warehouse in Apapa. Ada groups
both under Lagos. She can open Lagos to see those two sites or search
for one by name. A company with no office can leave its list empty.

**Local practice only.** Adding a location does not start attendance
tracking. This page has no GPS, fingerprint collection, time clocks or
payroll actions. Use made-up business information only.

## Try it

1. Follow the [company guide](EASEHR_ENGINEERING_PROGRESS_14.md). Stop
   older servers and back up the database. From the repository root run
   `uv sync --locked`, start local PostgreSQL and Mailpit, and run
   `uv run alembic upgrade head`. Check that migration 0021 applied.
2. Start the local server.

```sh
uv run uvicorn easehr.modules.authentication.passkey_app:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

3. [Sign in](http://localhost:8765/login) as the Root Owner with one
   of two registered non-syncable keys. Open **Manage company locations**
   within five minutes. Sign in again if that time has passed.
4. Check the company name and ID. Choose **Add location**. Use code
   `LAG`, name Lagos, type Region and time zone `Africa/Lagos`. Leave the
   parent blank. Save and check the confirmation.
5. Choose **Add child** on Lagos. Use code `IKJ`, name Ikeja Office and
   type Branch. Check that the parent code is `LAG`. Choose the time zone
   and save. Repeat with `APA` for Apapa Warehouse.
6. Select **Top level**, then **View children** on Lagos. Search for
   `IKJ` to find the office directly. **Load more** fetches another page
   of up to 50 locations.

## What can change?

- A code stays with its location, even when closed. Use 1–32 letters,
  digits, underscores or hyphens. Start with a letter or digit. The
  page converts letters to uppercase. Different companies can reuse codes.
- The owner can edit the name, type, time zone, optional address and
  parent. Choose a named time zone like `Africa/Accra` or use `UTC`.
  A zone is stored for future schedules. Leave still uses UTC.
- Move a site by editing the parent code. Clear it to place the site
  at the top level. A parent must be active and in the same company.
  A location cannot sit under itself or under one of its descendants.
- Close or move active children before closing a region. Reopen parents
  before their children. Closed records stay visible. **History** shows
  who changed the site, the time and the values saved at each step.
- If an action fails, reload and check the latest history before retrying.
  Another tab may have saved a newer version. Check the time zone, code,
  parent and sign-in time too.

## Security review

Only an active Root Owner can use this local page. PostgreSQL checks
the company and owner again. App accounts cannot edit the tables directly.
Location history contains previous addresses, so never use a home address.
A compromised owner account could still move or close sites. Independent
approval and alerts are needed before changes affect access or pay.

Run `bash scripts/db_roles.sh test` for the isolated suite. The paging test
uses 524 fictional branches. It checks correctness and does not measure
enterprise performance. Downgrading is blocked to preserve site history.

## Where attendance goes next

Read the [architecture](EASEHR_ATTENDANCE_ARCHITECTURE.md),
[scenario catalogue](EASEHR_ATTENDANCE_SCENARIOS.md) and
[security model](EASEHR_ATTENDANCE_SECURITY_MODEL.md). Bulk imports,
location groups, employee assignments, official duties and attendance
verification are future work.

## Upgrade check

We upgraded a separate PostgreSQL 16 database from 0020 to 0021.
A remote company still had an empty location list. Adding its first
region created one history entry. Its existing membership and 21-day
annual leave allowance stayed in place.
