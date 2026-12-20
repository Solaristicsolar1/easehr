# EaseHR security policy — Phase 5.3B.3B

**Current decision — local development with made-up data only.** These
rules describe what future releases must do. Writing a rule does not
make the software enforce it. See the [review](SECURITY_REVIEW.md) for
implemented safeguards and the [threat model](THREAT_MODEL.md) for risks R1–R6.

## Who may do what?

Start with no access. Allow an action only when the server can confirm
the person, company, permission and record. If any check fails or cannot
run, stop the action. Hiding a button is never enough.

| Role | Allowed scope | Important limit |
| --- | --- | --- |
| Employee | Records shared with them in the selected company | Knowing a record number gives no access. |
| HR manager | Tasks explicitly delegated in that company | Cannot promote themselves to Root Owner. |
| Root Owner | Ownership, billing and delegation for one company | No automatic access to confidential HR files, database administration or other companies. |
| Mail worker | Issue verification tickets for eligible users | Cannot redeem tickets or browse employee tables. |
| Application database role | Call the verification check | Cannot issue tickets or read the proof table directly. |
| Migration role | Apply reviewed database changes | Keep its credentials away from web requests and mail delivery. |
| Future AI assistant | Approved tools within the caller's current permissions | Cannot approve its own request or take instructions from uploaded files as permission. |

The database duties above reflect the current verification design.
The [local directory](../EASEHR_ENGINEERING_PROGRESS_10.md) enforces read scopes. The [employee page](../EASEHR_ENGINEERING_PROGRESS_16.md) limits job changes and suspension to HR. The Root Owner reviews restoration and termination. AI permissions remain future work.

Each active company must have exactly one Root Owner. For transfers,
require a fresh sign-in, a second factor and acceptance by the new owner.
Make both ownership changes together so a failure leaves the original
owner in place. Record the decision and notify both parties. See the
[local ownership exercise](../EASEHR_ENGINEERING_PROGRESS_12.md) for timing and limits.

## What must stay private?

- **Secrets** include passwords, password hashes, login sessions, recovery
  codes, verification links and database keys. Keep them out of source
  control, logs, screenshots, AI prompts and support tickets.
- **Personal records** include email addresses, payslips and employee files.
  Collect only what the task needs. Use made-up records in development.
  Before collecting real data, assign someone to set retention and deletion
  rules for records, exports, backups and audit history.
- **Audit records** explain who did what and when. Restrict who can read
  them. Use internal IDs instead of copying payslips or message bodies.

## Who checks a release?

The feature author records the relevant risk IDs, the test results and
what still needs work. The reviewer checks both an allowed action and a
denied action. The release owner keeps a feature off if evidence is missing.

| Before enabling | Evidence the reviewer needs |
| --- | --- |
| Company registration and invitations | R1, R3, R6 — check legal authority, domain eligibility, replay protection and independent approval for elevated roles. Test reviewer revocation and the one-time operator procedure. Local postmaster codes alone are insufficient. |
| Employee documents | Test access after suspension, withdrawal and expiry. Require current scanner signatures, key rotation and retention controls before launch. See the [local document guide](../EASEHR_ENGINEERING_PROGRESS_17.md). |
| Leave requests | Verify company isolation, manager reassignment, policy changes, concurrent decisions and privacy of leave types. Require local legal review before use. See the [leave guide](../EASEHR_ENGINEERING_PROGRESS_18.md). |
| Locations and attendance | Test cross-company access, stale edits and tree loops. Require independent review before a site change affects attendance. See the [security model](../EASEHR_ATTENDANCE_SECURITY_MODEL.md). |
| Public accounts | R1, R4, R5 — test mandatory multi-factor authentication (MFA), recovery, safe confirmation links, private error messages and request limits. MFA means proving identity in two different ways. |
| Live email | R2, R4, R5 — test encrypted delivery, trusted destinations, stale jobs, retry limits and failure alerts. Keep test inboxes separate. |
| Company records | R3, R4, R6 — test two companies, revoked roles, failed ownership transfers, restricted exports and audit history. Restore a backup in isolation and check access again. |
| AI tools | R3, R4, R6 — check permissions again at execution. Require human approval for sensitive changes and exports. If the company, action or data changes, ask again. Test refusal and cancellation. |

For every code change, review the diff for secrets, run Ruff and the
[isolated test suite](SECURITY_REVIEW.md#repeat-the-checks), then record
skips and failures. Passing today's suite cannot prove a future feature is safe.

## If something goes wrong

Suppose someone posts a screenshot containing a live email link.

1. **Report privately.** Tell the project maintainer when and where it
   happened. Use a record ID if available. Never copy the link into a
   public issue. Set up and test a private reporting channel before launch.
2. **Contain the risk.** The authorised operator should invalidate the
   ticket and restrict access to the screenshot. For wider incidents, pause
   affected jobs, revoke sessions or rotate exposed keys as appropriate.
3. **Check the impact.** Preserve restricted evidence and a timeline.
   Identify affected companies and check whether the ticket was used.
   Removing a screenshot alone cannot undo a sign-in.
4. **Recover carefully.** Fix the cause, add a test and verify that old
   access fails. The release owner should confirm recovery before reopening
   access. The privacy lead assesses who needs notice and by when.
5. **Learn.** Record what changed, who owns follow-up work and which test
   would catch the same problem next time.
