# Phase 6.6 — Worker and contract history

Ada joins Green Farm as an independent contractor from January through June.
In July she becomes an employee. HR records both agreements. Ada can open her
history and see what changed and when. Her sign-in role stays the same.

## Try it with fictional records

1. Back up your local database and run `uv run alembic upgrade head`.
   Use the [employee records guide](EASEHR_ENGINEERING_PROGRESS_16.md) to
   open the practice app and sign in as HR. Use a passkey from a pair of
   registered non-syncable keys. Agreement access needs a sign-in from the
   last five minutes.
2. Open **Employee profiles and work history**. Choose Green Farm and Ada.
   Under **Agreement history**, select **View agreements**. Pick the worker
   relationship, contract term and effective date. A fixed term needs an end
   date. An open-ended agreement leaves it blank. A project can have either.
3. Select **Save agreement**. Check the worker and company in the confirmation.
   Save another version when the terms change. The effective date can match
   the latest version for a correction or come later for a change. Earlier
   versions stay visible. If someone else saves first, reload and check their
   change before entering yours again.
4. To see Ada’s view, stop the practice server, start the [local accounts
   app](EASEHR_ENGINEERING_PROGRESS_23.md), and sign in as Ada with a fresh
   qualifying passkey. Under **Companies**, open Green Farm and select Ada
   in the directory. The newest agreement appears first. Older records are
   available in groups of 25.

## Who can do what?

HR can record terms for an active person with the employee login role in the
same company. That role can belong to a contractor or an agency worker too.
A worker can read their own records. HR and the root owner can read records for
people with the employee role. Managing someone or reviewing company security
does not grant access to that person’s agreements.

The database checks the session, company, worker and permissions on each call.
Each save keeps the author, recording time and version. Two saves based on
the same version cannot both succeed. The company dashboard only reads
history. The practice profile is where HR enters terms.

## Boundaries and next steps

This first version tracks one sequence of agreements per company membership.
It does not model simultaneous contracts, payroll, legal rights, detailed
benefit terms or historical imports out of date order. An end date is a
record for people to review. It triggers no dismissal, renewal or account
change. Those decisions need their own authorised workflows.

Next, connect the existing document and leave workflows to the company
dashboard. Keep downloads private and recheck permission at the moment
someone acts.

## What the tests check

The tests follow Ada from a fixed-term contractor to an open-ended employee.
They check that both versions remain readable, a manager cannot open Ada’s
agreements, a different company cannot read them, and an old session or
stale version cannot save a change. Browser tests enter an agreement on a
phone-sized screen and open agreement history from the company dashboard.
