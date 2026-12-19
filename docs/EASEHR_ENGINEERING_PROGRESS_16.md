# Phase 5.9 — Employee records and leaving a company

Ada works at Green Farm. She moves from Sales to Operations. HR chooses
her new job and manager. Ada can see what changed. Her old manager loses
access to her profile on the next request. Her employee number stays
the same.

## Try it locally

Use made-up data. Follow the [company setup guide](EASEHR_ENGINEERING_PROGRESS_14.md)
and the [reviewer guide](EASEHR_ENGINEERING_PROGRESS_15.md) to invite
an HR officer, a manager and an employee. Stop older servers and back up
the database before running `uv run alembic upgrade head`. Restart the
local server using the company setup guide.

1. Sign in. Choose **Employee profiles and work history** or open
   [Employee records](http://localhost:8765/workforce).
2. Pick a company and a person. Check the company ID and employee number
   before acting. Names can repeat. The list loads 100 people at a time.
3. As HR, pick a job and a manager or choose **No manager**. Select
   **Save assignment**. The owner creates jobs under **Invite staff**.
   An archived job cannot be picked for a new assignment.
4. Check the newest entry under **Work history**. If another person
   changed the record first, reload and review the new facts before
   trying again.

Records require a sign-in less than five minutes old. To work with
someone else's record, register two non-syncable keys and sign in
with one. Use separate browser profiles when playing different people.

## Who can see what?

| Person | What the employee page shows |
| --- | --- |
| Active member | Their own name, employee number, sign-in email, job, manager and work history |
| Manager | Also sees current direct reports, their names, jobs and manager. No report email, employee number or history. |
| HR | Also sees ordinary employee records and history. Can change jobs, change managers and suspend access. |
| Root Owner | Also sees ordinary employee records and history. Reviews HR suspensions. |
| Administrator or security reviewer | Personal record only. Existing security tools have separate rules. |

The company directory is a separate page. The employee page gives no one
else your sign-in email. This phase collects no bank details, government
IDs, salary, medical information or home address.

## When Ada leaves

1. HR checks the departure request with a trusted contact. HR selects
   Ada and chooses **Suspend access**. This stops new requests for Green
   Farm, including the directory. It also stops active recovery for this
   company. It leaves her other company memberships alone.
2. The owner checks the decision independently. If it was a mistake,
   choose **Restore access**. This signs Ada out of all companies and
   clears unfinished passkey sign-ins. Ada signs in again. This does
   not automatically reopen an interrupted recovery case.
3. For a confirmed departure, choose **Terminate employment** and enter
   Ada’s employee number. The number helps avoid a mistaken click. The
   database requires a separate owner and a still-active HR officer.
   The owner cannot terminate anyone directly. If HR loses permission,
   stop and review the case. Never restore a departing worker just to
   work around a blocked approval.

A terminated membership stays suspended. Its history stays available
to HR and the owner. There is no rehire or undo button. This workflow
covers ordinary employees only. It cannot restore a removed owner or
change someone's access role. Use the [ownership guide](EASEHR_ENGINEERING_PROGRESS_12.md)
for owner changes and administrator suspension.

## Security review and limits

- Migration 0018 keeps existing numbers, fills missing numbers and adds
  an **Existing record** entry. Its timestamp marks the upgrade, not a
  hire date. **Joined** marks a new membership. History shows assignments
  and departure actions. It uses current names for linked managers and
  jobs. It is not a complete legal employment file. Downgrading would
  lose history, so the migration blocks it.
- Each change stores the actor, company, membership, time and version.
  The database checks permissions even if someone edits the web request.
  The app roles cannot read or edit the history table directly.
- An HR officer can temporarily block access or change who can see a
  direct report. Two people could also cooperate to misuse their roles.
  Before launch, add independent alerts, a dispute process, protected
  audit copies, and a policy for retaining or deleting former employees'
  records. Test real hardware keys. Revoking access cannot erase a page
  or screenshot someone already saved.
- Run `bash scripts/db_roles.sh test` for the isolated test suite. Tests
  cover company boundaries, competing changes, manager access, recovery,
  departure, restoration, database permissions and a mobile browser view.
