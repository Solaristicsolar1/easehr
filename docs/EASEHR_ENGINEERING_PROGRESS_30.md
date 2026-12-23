# Phase 6.10 — Contract reminders

Ada’s agreement ends on June 30. On May 31 the worker puts a reminder on
HR’s company dashboard. June 30 still counts as an active day. On July 1
the Root Owner also sees the overdue reminder. Dates use UTC.

When HR records a new agreement, the old reminder disappears on the next
refresh. A new end date gets its own deadline. An open-ended agreement has
no deadline. The most recently recorded version wins, including when it
starts in the future. HR should check for gaps between agreements.

People decide what to do next. A reminder cannot change pay, extend a
contract, dismiss Ada or disable her account.

## Try it with a fictional employee

1. Back up your local database. Stop the account server and deadline worker.
   From the repository root run these commands.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
(cd web && npm ci --ignore-scripts && npm run build)
```

2. Check for `0025_contract_reminders (head)`. The migration schedules the
   latest dated agreement for each existing worker. Follow the [agreement
   guide](EASEHR_ENGINEERING_PROGRESS_26.md) to record a fictional contract
   ending in 10 days. Stop the practice server.
3. Start the worker in one terminal and the account server in another.

```bash
uv run python -m easehr.modules.organisations.deadlines
```

```bash
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

4. Sign in as HR with a registered non-syncable key from a pair. Open
   [Companies](http://localhost:8765/companies), select the company, then
   find **Contract review**. Choose **Refresh reminders** after the worker
   runs. An idle worker checks every 30 seconds. Select **View agreement**
   to check the latest terms before acting.
5. Use a different fictional worker with a contract that ended yesterday to
   try the Root Owner view. Make sure both sign-ins are under five minutes old.

The dashboard shows up to 50 reminders per page, oldest end date first.
Only active employee-role records appear. The worker must run for new
reminders and owner escalation. Delivery is through the dashboard only.
The 30-day window is fixed in this version.

## LangGraph lesson

Imagine a calendar with one sticky note per person. The database replaces
the note when someone records a new contract. The worker picks a due note
and gives LangGraph one number, the days left. Names and IDs stay outside
the graph. The supervisor chooses the contract node when it sees that field.
The node returns a proposed stage. PostgreSQL checks the version and date
again before saving it. If the worker crashes, PostgreSQL releases the lock
and the next worker can try again.

Read the complete [supervisor](../src/easehr/modules/organisations/supervisor.py),
[worker](../src/easehr/modules/organisations/deadlines.py) and
[database rules](../src/easehr/database/migrations/versions/0025_contract_reminders.py).
The same supervisor still handles complaint routing. Each run takes its own
input. These rules work locally without a model or API key.

Try the graph from the repository root. Predict each answer first.

```bash
uv run python - <<'PY'
from easehr.modules.organisations.supervisor import supervisor

for days in (31, 30, 0, -1):
    print(days, supervisor.invoke({"days_left": days}))
PY
```

Expect waiting, upcoming, upcoming and overdue. The worker normally skips
31 because the database keeps it waiting. Zero means today. A negative
number means the deadline has passed.

The tests check these boundaries, two workers trying at once, an interrupted
transaction, company permissions, a mobile screen and an open-ended renewal.
