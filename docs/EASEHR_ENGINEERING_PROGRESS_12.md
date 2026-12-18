# Phase 5.6B — Keep a company running when its owner is away

Ada runs Green Farm. She names Ben as the person who can take over if
something happens to her. Ben uses his own account. He never needs Ada's
password, fingerprint or keys. His new job applies only to Green Farm.

**Use made-up accounts on a local test machine.** Root Owner means the
person who manages this company in EaseHR. Changing that role does not
transfer company shares, inheritance rights or legal ownership.

## Pick the right response

| What happened? | What to do |
| --- | --- |
| Ada lost a key but has a spare | Use the spare and remove the missing key. Keep the same owner. |
| Ada is retiring and can sign in | Start a planned transfer to a trusted administrator. |
| Ada lost every key, died or cannot act | Check legal authority outside EaseHR. Use the emergency plan only if Ada already set it up and it is still valid. |
| An administrator has left | The current Root Owner can suspend that administrator in this company. No transfer is needed. |
| A request looks suspicious | A named participant should stop the pending plan immediately and contact security through a known channel. |
| There is no valid plan, no eligible reviewer or no authorised decision-maker | Stop. Escalate for formal company and legal verification. There is no support override. |

If a device may have been stolen, report it immediately. A transfer request
alone does not lock the owner's account. Contain the incident first, even
if doing so stops the plan. Suspending the owner or disabling their account
can close the directory and invalidate succession. Never keep a compromised
account active just to finish a transfer.

## Start here

1. Run `bash scripts/db_roles.sh test` for the isolated exercise. It creates
   example users and simulates the passage of time in the test database.
   Nobody can skip a waiting period from the ownership page.
2. For existing local test data, stop old app processes and run
   `uv run alembic upgrade head` through 0014. Follow the
   [sign-in guide](EASEHR_ENGINEERING_PROGRESS_08.md). Each participant
   needs two registered non-syncable passkeys. Sign in with one of them
   within five minutes of **each** decision. Keep a spare separately.
3. Open **Show my companies**, select the company and expand the review
   IDs in the [directory](EASEHR_ENGINEERING_PROGRESS_10.md). Check the
   company ID and local membership IDs against trusted records. Two people
   can have the same name. Use separate private browser profiles.
4. Choose **Manage company ownership** or open
   **http://localhost:8765/ownership**. Select the action, enter the IDs,
   review the summary and confirm. Local alerts go to Mailpit. Keep the
   plan ID private. Knowing the ID alone gives no permission.

## Planned transfer

Ada nominates an active administrator who is not a security reviewer.
Ben must wait 24 hours and accept before 72 hours have passed since the
proposal. Either person can stop the plan before completion. A company
can have one pending plan at a time. Starting a planned transfer while
a standby plan exists requires cancelling the standby plan first.

## Emergency plan

1. **Before an emergency**, Ada names three different people. Ben is an
   administrator, Chi works in HR and Dee is an administrator explicitly
   assigned as a security reviewer. Ben cannot be a security reviewer.
   Everyone receives an alert. The plan becomes usable after seven days.
   Unused standby plans expire 365 days after creation. Schedule a review
   ahead of time and replace the plan when personnel change.
2. **When help is needed**, Chi checks the original plan, company records
   and authority to proceed. For death or incapacity, seek qualified legal
   review. Do not upload medical records or legal papers to the form.
3. **Within 24 hours**, Dee independently checks the evidence and contacts
   the authorised company representatives through previously verified
   channels. Confirmation begins a 72-hour period to raise objections.
4. **After the hold**, Ben has 24 hours to accept. He must use his own
   fresh sign-in and match the plan, company and nominee IDs. Any named
   participant can stop the plan before acceptance. An expired step
   cannot be extended by a reviewer. A new plan requires the owner.

## What changes

Both membership changes happen together. Ben becomes the only Root Owner.
Ada's old membership becomes a suspended employee membership. Both people
are signed out across all companies and pending passkey requests end.
Their other company roles and personal sign-in credentials stay unchanged.
Ben signs in again. Ownership gives no automatic access to private HR files.

Suspending an administrator instead removes their access to this company
on the next check and clears their security reviewer designation. It does
not sign them out of unrelated companies. Review and replace affected plans.

## Security review and limits

- The database checks roles, account status, sign-in strength, timing and
  company scope. Changes to a participant's relevant membership, account
  status, email, password or removal of a passkey invalidate pending plans.
  A restored role cannot revive an old approval.
- Successful decisions record IDs, times and actions. Authenticated refusals
  record a generic denial. The ordinary app and mail worker cannot edit the
  history. The trusted MFA service and database owner must be protected.
- A failed alert blocks a transfer. A protective cancellation or suspension
  can still succeed during a mail outage. An email sent before a transaction
  fails can describe a change that never committed. Verify the actual roles.
- The tests use simulated strong sessions for transfer decisions. Real
  hardware, legal checks, reviewer appointments, reliable alert delivery,
  dispute resolution and independent audit retention still need review.
  The app cannot establish that the people really checked the documents.
  There is no automatic recovery when all decision-makers are gone.
