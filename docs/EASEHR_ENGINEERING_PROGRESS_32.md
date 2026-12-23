# Phase 6.11B — Group sites and check a location list

Imagine Green Farm has an office in Ikeja and a warehouse in Apapa.
They belong to different parts of the company. The owner wants a list
called WEST that includes both. A group works like a playlist. Adding
an office to one list leaves it in its original place and in other lists.

## Try it locally

Use fictional data. Back up the practice database and stop older servers.
Follow the [location guide](EASEHR_ENGINEERING_PROGRESS_19.md) to create
the region LAG and sites IKJ and APA. Stop the practice server.
From the project folder, run the following commands.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Check for migration `0027_location_groups`. [Sign in](http://localhost:8765/account)
as the Root Owner with one of two registered device-bound keys. Use
[Companies](http://localhost:8765/companies) within five minutes of sign-in.

1. Choose Green Farm and find **Company locations**.
2. Enter `WEST` and choose **Open or start group**. Keep the group code
   handy. You need it to reopen the list.
3. Enter `IKJ, APA, IKJ`. Select **Preview group**. Both copies of IKJ
   should say **Duplicate code**. Try LAG to see why a region cannot
   stand in for a physical site.
4. Enter `IKJ, APA`, preview again, read the names and choose **Save group WEST**.
5. Reopen WEST. Remove APA and preview. The warning shows which site will
   leave the group if you save. The warehouse itself stays open.

A group holds 1 to 500 existing sites. Use letters A–Z, digits, underscores
and hyphens for the group code. Start with a letter or digit and use up to
32 characters. You can replace the list. Deleting groups is future work.

## Check a spreadsheet before adding locations

Choose **Check a location CSV**. Paste these lines, including the header.

```csv
code,name,kind,zone,parent_code
NEW,"Lagos, West",branch,Africa/Lagos,LAG
IKJ,Ikeja,branch,Africa/Lagos,LAG
N1,North One,warehouse,UTC,
N1,North Two,warehouse,UTC,
```

Press **Check CSV**. With the example sites above, row 2 is ready, row 3
already exists and rows 4 and 5 repeat a code. **No location is created.**
Use the location guide to add a site individually.

Use one location per line. Quote names containing commas. Choose a type
from `country`, `region`, `headquarters`, `branch`, `warehouse`, `customer`,
`project` or `other`. Use an existing active parent or leave the last
field empty. A new parent in the same file cannot be used yet. Use up to
500 rows and 50,000 characters. The whole request must fit in 64 KiB.
Split large files into smaller batches. Never paste private addresses,
staff details or secrets.

## Why the app checks twice

Someone might close the warehouse while you are reading the preview.
The database checks the group version and every site version when you
save. If anything changed, reopen the group and check again. A saved
group shows the last saved codes. Preview again to see current issues.

The [input rules](../src/easehr/modules/organisations/location_groups.py)
parse the CSV. The [database function](../src/easehr/database/migrations/versions/0027_location_groups.py)
checks the owner and company and records each group version, who saved
it and when. A group cannot grant branch access, switch on tracking or
change pay. No AI key is needed.

Run `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test` after the web build
to check permissions, stale versions, cross-company isolation, CSV errors,
the database migration and the mobile dashboard.
