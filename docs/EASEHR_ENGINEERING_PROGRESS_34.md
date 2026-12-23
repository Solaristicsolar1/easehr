# Phase 6.11D — Each company sets its own geofences

Imagine a circle drawn around an office. Its **radius** is the distance
from the middle to the edge. A small office might use 50 metres. A
warehouse might need 300 metres. Each company gets its own settings.

| Example | Radius | Biggest GPS error accepted |
| --- | ---: | ---: |
| Green Farm default | 200 m | 20 m |
| Green Farm's Ikeja office | 50 m | 10 m |
| Blue School default | 80 m | 15 m |

If Green Farm changes its default radius, Ikeja keeps its own 50 m
radius. Blue School stays exactly as it was. A site can use just one
override. Leave the other box blank to follow the company default.

**Simulation only.** Geofencing starts off. Turning it on here lets the
owner test made-up points. It never reads a phone's position, records
attendance or changes pay.

## Try it locally

Use fictional data. Back up your practice database and stop older
servers. Use the [location guide](EASEHR_ENGINEERING_PROGRESS_19.md)
to create the IKJ branch. Stop that server. Run these commands from
the project folder and check for migration `0029_geofences`.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

1. [Sign in](http://localhost:8765/account) as Root Owner with one of two
   registered device-bound keys. Within five minutes, open
   [Companies](http://localhost:8765/companies) and choose Green Farm.
2. Under **Geofencing**, choose **Load geofence settings**. Set company
   geofencing to **On for simulation**, radius to 200 and maximum GPS
   error to 20. Save the company defaults.
3. Choose **Site boundaries**. Enter IKJ and select **Load site boundary**.
   Check the branch name. Use latitude 0 and longitude 0 for this fictional
   example. Set radius to 50 and maximum error to 10. Save the boundary.
4. Choose **Test a fictional point**. Try the examples below with just
   this one boundary configured.

| Latitude | Longitude | GPS error | Expected result |
| ---: | ---: | ---: | --- |
| 0 | 0 | 5 m | Inside Ikeja |
| 0 | 0.001 | 5 m | Outside |
| 0 | 0.00045 | 5 m | Review because the reading touches the edge |
| 0 | 0 | 25 m | Review because the reading is too uncertain |

5. Add another branch with the same centre and test 0, 0 again. The app
   asks for review because both branches are possible. No review ticket
   is created. Remove the extra boundary to undo this example.

## How the checks work

The starting values are 100 m and 30 m. The owner can choose a radius
from 10 to 5,000 m and maximum GPS error from 1 to 250 m, in whole metres.
These are demo limits. Turning the switch off keeps the saved boundaries.
Removing a boundary keeps its history. Editing or closing the underlying
site makes its old boundary inactive. Verify and save a new boundary
after a change.

The [browser simulator](../web/src/geofence.ts) estimates distance on
a spherical Earth. It draws a second circle around the test point using
the reported GPS error. For an inside result, that smaller circle must
fit fully inside one site without touching another. An outside result
requires enough accuracy for every site. Uncertain results need review.

The [server](../src/easehr/modules/organisations/geofences.py) accepts
settings only. The [database](../src/easehr/database/migrations/versions/0029_geofences.py)
checks the company, owner and versions. If another tab saves a change,
reload before trying again. The simulator uses the last loaded settings.
Only site centres and configuration history are stored. Test points stay
in the browser. Never enter an employee's home location as a site.

Run `(cd web && npm test)` and, after building, `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`.
