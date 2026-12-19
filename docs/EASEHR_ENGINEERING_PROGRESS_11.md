# Phase 5.6A — When an employee loses every key

Chi loses her phone and both sign-in keys. She still knows her password.
She calls security using the number in the staff directory. Nobody asks
her to read out her password. HR and security each check who she is.
After a day to raise an objection, Chi registers two new keys herself.

**For local testing with made-up accounts only.** This path covers an
active employee with one company membership, a verified email and a
working password. Even a second suspended membership rules it out.
Managers, HR, admins, owners and people who also lost their password
need separate review. Stop if the password or mailbox may be compromised.
Do not remove a role or another job to make someone eligible.

## If the request surprises you

Call security on a number you already trust. On a private test machine,
open **http://localhost:8765/recovery**, select **Stop a recovery I did
not request**, then enter the case ID from the alert and your password.
Never follow instructions from a caller or send them your password.

- Before security approves, this cancels the request.
- After approval, this stops setup and keeps the account locked. Old
  devices stay blocked. A disputed case needs investigation. This version
  deliberately provides no unlock button or dispute override.
- If you have no case ID or cannot use the page, contact security directly.

## How the local exercise works

Run `bash scripts/db_roles.sh test` for the disposable exercise. It uses
temporary officers, simulated credentials and Chromium virtual keys. The
test advances a database timestamp to exercise the hold. There is no
browser control for skipping it.

For an existing local test environment, stop older servers, apply
`uv run alembic upgrade head` through 0013 and follow the
[sign-in guide](EASEHR_ENGINEERING_PROGRESS_08.md). Use separate browser
profiles on a trusted computer. Mailpit catches alerts locally. Never use
real employee data. The owner can invite a new [security reviewer](EASEHR_ENGINEERING_PROGRESS_14.md).

1. **HR** checks the person in front of them against existing records.
   Sign in with a non-syncable passkey and a second such key already
   registered. In the company directory expand the IDs for review.
   Confirm the company ID and the employee's local membership ID.
   Choose **Lost all keys?** and the HR identity check. Give the case ID
   privately to the employee and the assigned security reviewer.
2. **Security** calls a number already on file. A different person with
   the admin role and explicit security reviewer designation in this
   company signs in using the same strong method. Match all three IDs.
   Record the callback within 24 hours. Each reviewer action needs a
   sign-in less than five minutes old. A normal admin cannot approve.
3. **EaseHR** ends all employee sessions and blocks normal sign-in and
   device changes. The employee gets a warning. The 24-hour hold starts
   after the local mail server accepts it. The first HR request alone
   never locks the employee out. Report urgent theft separately.
4. **The original HR reviewer** checks Chi again in person. During the
   next 24 hours, sign in again and select supervised handoff. Give Chi
   the single-use code privately. The screen hides it after one minute.
5. **Chi** uses a separate private browser to enter the case ID, handoff
   code and her current password. Complete both key registrations and
   their confirmation prompts within ten minutes of release, before the
   case expires. Store the spare away from the first key.
6. **Sign in again.** Completion removes previous passkeys, authenticator
   secrets and backup codes. Recovery itself opens no session, grants no
   role and shows no employee files.

If the code or setup expires, HR can start a fresh case. The account
stays blocked throughout another review and hold. A failed proof can
place the case in dispute. Contact security instead of trying to bypass it.

## Security review

- The server checks the company, employee, owner and reviewers again
  during recovery. Changes to a participant's password, email, account
  status or relevant membership stop an open case. Removing an approver's
  passkey also stops it. Concurrent approvals cannot consume one step twice.
- The database saves a fingerprint of the handoff code. The audit trail
  records case IDs, actor IDs, actions and times. Keep identity documents,
  callback numbers and secrets out of it. A denied claim records the
  targeted account ID, which cannot establish who made the attempt.
- A human must actually perform each check. The software records an
  attestation. It cannot prove a meeting took place, prove keys are on
  separate hardware or prevent two officers from colluding.
- The local mail server must accept notices before each corresponding
  transaction finishes. A failed send can roll it back. An accepted
  message can outlive a failed commit. Before production, add reliable
  notification delivery, an independent dispute process, reviewer
  appointment controls, audit retention and hardware testing. The MFA
  service and database operator remain trusted. Keep credentials private.
  Downgrade refuses to discard existing recovery history.
