# Phase 6.8 — Remembering leave deadlines

Ada asks for Friday off. Her manager has through Friday in UTC to decide.
If the request is still waiting on Saturday, EaseHR shows it as expired and
releases the reserved days. The new worker saves that result in the database.
It leaves the manager decision blank. Only a person can approve or reject leave.

## What happens if the computer stops?

When Ada applies, PostgreSQL saves her request and a task to check it together.
If saving fails, both changes roll back. Each request has one task. The task
holds the request ID, due date, outcome and completion time. It carries no
names, leave categories or notes.

If the manager acts first, or the request is withdrawn or cancelled, the task
is marked `superseded`. That means it has nothing left to do. If two workers
try to check the same request, one skips the row while the other has it locked.
The worker saves expiry and completes the task in one transaction. An interrupted
transaction leaves the task ready for another attempt.

The calendar still calculates availability while the worker is offline.
Starting it again catches up on missed deadlines. The recorded close time
shows when the worker processed the request. The due date follows the first
day of leave, even if the computer was off for several days.

## Run it locally

Use the [local accounts setup](EASEHR_ENGINEERING_PROGRESS_23.md). Back up
your development database and keep your original keys. Stop older application
processes, then run these commands from the repository root.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
uv run alembic current
uv run python -m easehr.modules.organisations.deadlines
```

Look for `0023_leave_events (head)` before starting the worker. The migration
schedules existing pending requests too. Keep the worker terminal open and
start the account server in another terminal. Use the [leave walkthrough](EASEHR_ENGINEERING_PROGRESS_27.md)
with fictional accounts. Stop the worker with Ctrl+C. It checks every 30 seconds
when idle. After five consecutive database failures it exits. Check the database
and restart the last command. Logs omit request details.

To test recovery without waiting overnight, run the isolated tests from a Bash
terminal. They create an old fictional request and simulate an interruption.

```bash
PYTEST_ADDOPTS="-k deadline" bash scripts/db_roles.sh test
```

## Security and limits

The local worker uses the existing runtime database role. Its deadline function
takes no arguments and reports only whether it processed a request. The database
chooses a due task and checks the actual request again. Application roles have
no direct access to the task table. The worker cannot select a person or supply
a decision through this function.

This first task runs entirely in PostgreSQL. Redis, Celery and external delivery
are future work. Sending a message or calling another system will need its own
duplicate protection and delivery checks. Keep the worker running locally for
the demo. An always-on service still needs monitoring.
