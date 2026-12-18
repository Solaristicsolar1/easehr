# Phase 5.5A — What if my sign-in device goes missing?

**Report the loss right away.** Use the security number in your company
directory. Use a trusted computer. Ask IT to lock the missing device and
protect your work email. If the device might be unlocked, treat it as stolen.
Never send anyone a password, QR image, PIN or backup code.

EaseHR currently runs locally with test accounts. The first two examples
use features you can test now. The third describes the broader policy we recommend
before real companies use the system.

## Ada lost her Google Authenticator phone

Ada has a password and a backup code stored away from her phone. She has
never added a passkey. On a private test machine she follows the
[replacement steps](EASEHR_ENGINEERING_PROGRESS_06.md#lost-phone-or-new-phone)
and enters the backup code herself.

1. Once EaseHR accepts both, it spends the code, blocks the old authenticator,
   ends all browser sessions and cancels unfinished passkey setup.
2. Ada scans the new QR on a safe phone and proves it works with six digits.
   She saves the ten new backup codes separately. All old backup codes stop
   working. She signs in again with a fresh number.
3. If the QR expires after ten minutes, the old phone stays blocked.
   She starts over with a different unused backup code. If she has none,
   she follows the last example below.

If Ada still has her old phone and is simply upgrading, she can enter a
fresh six-digit number instead. That keeps the old phone working until
the switch succeeds. **Use the backup code for a missing phone.**

## Ben lost a passkey on the bus

Ben registered a spare FIDO2 key and kept it in a safe. He uses his password
and spare key at [Manage passkeys](EASEHR_ENGINEERING_PROGRESS_07.md).
He chooses **Verify and list keys**, checks the name and ID, then chooses
**Remove a key** for the lost one. He approves with the spare. This signs
out all browsers. He registers a replacement and tests it separately.

If the lost passkey was synced, removing it revokes every copy of that
credential in EaseHR. Ben also secures his sync account and removes the
missing device there. Signing out everywhere alone leaves the key usable.
Two keys in the same bag can disappear together. Test a spare stored
elsewhere before you need it.

## Chi lost every key, or someone is pretending to be Chi

See the [local employee recovery guide](EASEHR_ENGINEERING_PROGRESS_11.md) for the implemented subset. A caller claiming to be the director
might be an impostor. A password, email link, employee number, video call
or manager's word alone cannot unlock this account. Once a passkey is
registered, authenticator backup codes cannot replace it.

Recommended company procedure for a future assisted recovery service:

1. Security records the report and time, checks the account using existing
   records and contains credible risk. Suspend access and end sessions.
   A stranger's report alone should never trigger an automatic lockout.
   Keep payroll changes on hold during investigation.
2. A trained verifier checks Chi in person against existing HR records.
   Contact Chi through a previously verified channel. Never use a new
   number supplied in the request. Escalate when proof is insufficient.
3. Require separate HR and security approvals. Neither may be Chi or
   approve twice. Check company scope. If the identity spans companies,
   a single company must never reset the whole identity.
4. Notify the original contacts, allow a dispute period (proposed 24 hours)
   and stop if challenged. Recheck eligibility and both approvals. Give
   only a short, single-use opportunity to register new keys under
   supervision. It must never open HR data or change permissions.
5. Revoke old credentials and pending requests, rotate any exposed password,
   verify two independent keys, then require a fresh sign-in. Notify Chi,
   review recent activity and retain the decision log without secrets.

For owners, set up an [emergency plan](EASEHR_ENGINEERING_PROGRESS_12.md) in advance. If nobody
eligible remains, keep access suspended and escalate for formal ownership
verification. Never share an owner account or edit MFA rows to get in.
Until these controls exist, use fake accounts only. A lost last key can
mean permanent loss of access.

## Developer checks

Stop older app processes before running `uv run alembic upgrade head`.
Migration 0011 recognises past incomplete recoveries by fewer than ten
remaining hashes on an active factor. It blocks that phone, clears any old
QR and triggers session and challenge cancellation. Affected users need
another unused code. Downgrade refuses while a blocked phone exists.

Run `bash scripts/db_roles.sh test`. Check that expired setup cannot revive
the old phone, the old browser is rejected, pending key setup disappears
and another unused code can restart recovery. Alerts go to local Mailpit
after commit. Delivery is best effort. Never rely on receiving an alert
to know that access has been blocked.
