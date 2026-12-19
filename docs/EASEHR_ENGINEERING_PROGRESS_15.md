# Phase 5.8 — Two people check powerful roles

Imagine someone steals Ada’s signed-in laptop. Ada owns Green Farm.
The thief tries to invite a friend as an administrator. EaseHR refuses.
Pat, a security reviewer at Green Farm, must start that invitation.
Pat cannot approve it. Ada must check it, and the friend must still
prove they control the invited account.

**Local practice only.** Use made-up names and addresses. The shared
Mailpit inbox lets anyone with inbox access read the codes.

## Who does what?

| Access requested | Who proposes it? | Who approves it? |
| --- | --- | --- |
| Employee | HR or Root Owner | Root Owner |
| Manager, HR, Administrator or security reviewer | Security reviewer | Root Owner |
| Root Owner | Use the [ownership transfer process](EASEHR_ENGINEERING_PROGRESS_12.md) | Separate transfer checks apply |

The owner can still approve their own ordinary employee proposals.
A job title like “Administrator” gives no extra access. The access role
controls permissions. A security reviewer is an administrator with
additional powers over recovery and incidents. Choose carefully.

## Set up the first reviewer once

1. Follow the [company setup guide](EASEHR_ENGINEERING_PROGRESS_14.md).
   Stop old servers, back up the database and apply migration 0017 with
   `uv run alembic upgrade head`. This cancels pending privileged
   invitations from the old rules. Review existing administrators and
   reviewers separately. Their access stays in place. Going back to
   the old approval rule is blocked.
2. Ada invites Pat as an **Employee**. Pat accepts. A trusted database
   operator who is separate from Ada and Pat checks their identities,
   Pat’s consent and the company’s written approval through a known
   contact. Never rely on a forwarded email or display name.
3. Pat registers two separate non-syncable keys and signs in with one.
   The operator checks the company ID, Pat’s account ID and verified
   email against the approved records. The account ID is the one Pat
   saved at signup. It differs from the employee number.
4. Within five minutes, the operator uses the database migration account
   in a private psql session. Enter the checked values at the prompts.

```sql
\prompt 'Company ID: ' company
\prompt 'Employee account ID: ' candidate
\prompt 'Verified email: ' address
SELECT public.first_reviewer(:'company'::uuid, :'candidate'::uuid, :'address');
```

A result of `t` means Pat is now a reviewer. EaseHR ends Pat’s sessions,
clears unfinished passkey challenges and records Pat’s ID and the database
login. Pat signs in again. If the result is `f`, stop and check the
details. Never edit the setup flag to try again. The app and its mail
and MFA accounts cannot run this step.

## Invite a second reviewer before a device goes missing

1. Pat opens **Invite staff**, selects Green Farm and proposes a second
   trusted person as **Administrator with security review powers**.
2. Ada opens **Invite staff** in her own browser. She checks the
   proposer’s ID against trusted records, the recipient’s email, job,
   manager and role. She has 48 hours to approve. If anything looks
   wrong, she cancels and contacts Pat using a known number.
3. The recipient has 24 hours to check the preview and join with the
   matching verified email and a fresh sign-in using one of two
   registered non-syncable keys. The code works once.

If Pat loses a key, follow the [security guide](security/SECURITY_POLICY.md).
Suspending Pat or removing reviewer permissions cancels Pat’s pending
invitations. The backup reviewer can make fresh proposals. If nobody
can review, privileged invitations stop. The first setup stays closed.
There is no automatic emergency override.

## What we tested and what still needs work

Run `bash scripts/db_roles.sh test` with the local test setup. Tests
simulate strong sessions and check the four privileged roles, duplicate
approvals, revoked access, first setup and ordinary employee onboarding.
The database links proposals, approvals, manual cancellations and joins
by invitation ID in `company_events`.

Separate accounts cannot prove separate people. A database operator can
also change records directly. Before launch, require two independent
people to verify first setup and emergency recovery, send alerts outside
the shared inbox, keep a protected copy of events and test physical keys.

We also tested the upgrade in a separate PostgreSQL 16 database with
five sample invitations. Only the employee code stayed active. An
early SQL export printed two percent signs in a PostgreSQL type name.
We fixed the exporter and repeated the upgrade from fresh SQL files.
