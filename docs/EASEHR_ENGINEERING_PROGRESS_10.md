# Phase 5.6 — Who can see the company directory?

Ada manages Ben at Green Farm. She also works at Blue School. She uses
one login for both jobs. When she opens Blue School, she sees only her own
entry there. She cannot see Red Club, even if someone sends her its ID.

## Try it with fake data

Run `bash scripts/db_roles.sh test` with Docker Compose and uv. The tests
create three temporary companies and try Ada's sign-in with different roles.
They also check what happens if her manager access is removed while she
is still signed in. The next request uses her new role.

For a local account, apply `uv run alembic upgrade head` through migration
0012. Follow the [sign-in guide](EASEHR_ENGINEERING_PROGRESS_08.md).
Choose **Show my companies** and then a company. A new user starts with
an empty list. Use [company registration and invitations](EASEHR_ENGINEERING_PROGRESS_14.md)
to create a membership. Editing an existing role is still pending.

## What does each role see?

Everyone starts with their own display name, local membership ID and role.
To see other people, register two separate non-syncable passkeys and sign
in with one of them. See the [key guide](EASEHR_ENGINEERING_PROGRESS_07.md).
A code, a synced key or a single registered key keeps the view at **self**.
Adding or removing a key ends current sessions.

| Role in this company | View with the stronger sign-in | What is added |
| --- | --- | --- |
| Employee | self | Nothing |
| Manager | team | Names and local IDs of direct reports |
| HR | directory | Active members' names and local IDs |
| Admin | roles | Active members' names, local IDs and roles |
| Root Owner | roles | The same directory information as Admin |

These are starting permissions for a read-only local directory. Each view
shows up to 100 entries in name order. No one receives global account IDs,
email addresses, salaries, private employee files or permission to reset
another person's login. Separate key registrations cannot prove that two
physical devices exist. Keep the spare somewhere safe.

## How the checks work

- The local browser app accepts an empty JSON object at POST `/companies`
  or one field called `organisation_id` at POST `/directory`. Both need
  the session cookie and the same local origin. The browser cannot set
  the actor, role or sign-in strength. A missing session gets 401. An
  unavailable or unrelated company gets the same 403 response.
- PostgreSQL reads membership and records together. Each person has at
  most one membership per company. Even the manager link must belong to
  that company. No connection remembers a previous company.
- A company must have exactly one active, verified Root Owner to appear.
  A unique index prevents a second owner. With no eligible owner, the
  directory closes for everyone in that company. Plan ownership continuity
  before rollout using the [ownership guide](EASEHR_ENGINEERING_PROGRESS_12.md). Suspending a single membership leaves other jobs alone.
- Ordinary web and mail accounts cannot call the database function.
  The trusted MFA service can call it after checking the cookie. It cannot
  read or edit the membership and audit tables directly. Protect that
  service because it can issue sessions.
- For authenticated requests the audit table records the account ID, time,
  action, selected company when applicable and whether access was allowed.
  It stores no names, passwords or session tokens. Already displayed data
  can remain visible until the next request. Sign out on shared machines.

## Before real use

Use only test data. Review the role map with each company. Add controlled
invitations, approval and audit for role changes, fresh verification for
sensitive writes and independent audit
retention. Back up membership and audit data before any downgrade.
Every future HR route, export and background job needs its own access
check. [Assisted recovery](EASEHR_ENGINEERING_PROGRESS_11.md) requires
separate approvals. Directory access alone cannot approve recovery.
