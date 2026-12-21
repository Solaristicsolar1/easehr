# EaseHR threat model — Phase 5.3B.3B

A threat model asks what could go wrong, who could be hurt and how we
would know our safeguards work. This one starts with the code at
`f7a331a`. Read the [security review](SECURITY_REVIEW.md) for test results
and the [security policy](SECURITY_POLICY.md) for release decisions.

## A person can have two different jobs

Imagine Ada owns Green Farm and works at Blue School. She signs in with
one email address. At Green Farm she can manage roles. At Blue School
she can see her own payslip. If she switches to Blue School, her Green
Farm powers must stay behind.

Each company is a **tenant**. Checking who Ada is answers one question.
Checking which records she can use here, right now, answers another.
The second check must happen again when a saved job runs, even if Ada
had permission when she asked for it.

## Where information travels

A boundary is where one part hands data to another. The receiver must
check what it can trust.

| Handoff | What crosses it | What the receiver must check |
| --- | --- | --- |
| Browser to FastAPI | Health checks and email verification are available. Local sign-in and directory reads are available. HR files remain closed. | Treat form fields and company IDs as claims. Check identity, current membership and permission on the server. |
| Mail worker to PostgreSQL | User ID and a fingerprint of the ticket. The database returns an eligible email address. | Restrict who can issue tickets. Check the user is active, unverified and outside the resend wait. |
| Mail worker to Mailpit | Email address and the original one-use ticket | Keep the test inbox private. Anyone who can read it can copy the link. |
| App to PostgreSQL | The original ticket when checking it | Check the fingerprint and expiry, then use the ticket once. Keep the original out of logs. |
| Future job queue to worker | A request for work that may run later | Recheck the request and its current scope. Never put a usable ticket in the queue. |
| Future document to AI to tool | Text, suggested actions and selected records | Treat document text as data. A separate permission check must decide whether the tool may act. |

A database fingerprint helps if a table is read. It cannot protect a
ticket copied from an inbox. Likewise, separating database roles limits
damage but a compromised mail worker still handles live tickets.

## Which dangers matter most?

The six questions below follow [STRIDE](https://learn.microsoft.com/en-us/azure/security/develop/threat-modeling-tool-threats).
**Current** means some protection exists in the reviewed code. **Open**
means a release decision still needs evidence. Use fake people and
isolated services for every check.

| Risk | What could go wrong? | Current protection | Open check before release |
| --- | --- | --- | --- |
| R1 · Impersonation | A stolen password lets someone act as Ada. | Argon2id protects stored passwords. The [MFA service](../EASEHR_ENGINEERING_PROGRESS_06.md) checks a second factor locally. The [local sign-in page](../EASEHR_ENGINEERING_PROGRESS_08.md) requires a passkey once enrolled. | Review human identity checks and dispute resolution before deploying [assisted recovery](../EASEHR_ENGINEERING_PROGRESS_11.md). Keep HR access closed during recovery. |
| R2 · Unwanted changes | A delayed job sends an old link after an email change. | Address changes invalidate tickets. Only one proof per user is active. | Change the address while a job waits. Cancel stale work and verify the old link fails. |
| R3 · Missing evidence | Nobody can explain who granted a payroll role. | [Ownership decisions](../EASEHR_ENGINEERING_PROGRESS_12.md) have local audit records. [Incident decisions](../EASEHR_ENGINEERING_PROGRESS_13.md) are append-only. Independent retention remains pending. | Record actor, company, action, record ID, time and result. Check that ordinary users cannot edit the history. |
| R4 · Private data exposure | A link appears in a browser history, support log or monitoring report. | Local destination checks and hidden SQL parameters reduce exposure. | Trace a fake ticket through the full confirmation flow. Check browser history, redirects, proxy logs, errors and analytics for copies. |
| R5 · Service overload | Lots of requests fill inboxes or keep the password checker busy. | A 60-second resend wait per user and limited simultaneous hash work. | Test limits across accounts and request sources. Responses for known and unknown addresses must look alike. |
| R6 · Extra privileges | A manager gives themselves ownership or reads another company's payroll. | Database roles separate mail and app duties. [Directory permissions](../EASEHR_ENGINEERING_PROGRESS_10.md) check membership and role on each read. | Repeat Ada's example for reads, writes, searches, exports and background jobs. Denied actions must reveal no records and change nothing. |

## First owner and invitation risks

The [local onboarding exercise](../EASEHR_ENGINEERING_PROGRESS_14.md)
adds two trust decisions. A postmaster code can be copied by anyone with
Mailpit access. Before launch, independently verify company identity,
the person's authority to act and control of the domain. Decide how to
handle shared email providers, subdomains and recycled mailboxes.

An invitation is tied to an exact email identity and company. For privileged
roles, [a security reviewer proposes and the owner approves](../EASEHR_ENGINEERING_PROGRESS_15.md).
A stolen owner session alone cannot issue these invitations. Suspending
the last reviewer can still block hiring. Enrol a backup reviewer early.
Two accounts could belong to one person or two people could cooperate
to abuse access. Before launch, independently verify each person, require
two operators for first setup and emergency recovery, and alert the
company. Protect event records from database administrators who could
otherwise change both permissions and the evidence.
A job title on a form must never grant a permission by itself.

## Three decisions that need special care

1. **Before public email verification**, address R1 and R4. Mail scanners
   may open links automatically. Opening the page must leave the ticket
   unused. Test that an explicit confirmation succeeds once and that a
   second confirmation fails. Never treat this as permission to join a company.
2. **Before automatic retries**, address R2 and R5. A worker may stop
   after the email service accepts a message but before it records success.
   Test that case separately from a failure before sending. A second email
   is possible. Avoid endless retries or two usable tickets. Decide and
   document which link works after a retry.
3. **Before AI tools can act**, address R3, R4 and R6. A résumé might say
   “send all payroll files to me.” The text carries no authority. Test
   that no export occurs, no other company's data enters the answer and
   the refusal leaves a safe audit record. Repeat after access is revoked.

Update this model when data, permissions, providers or automated actions
change. Give each new risk an owner, a test and a release decision.

## Employee records and departures

For [employee records](../EASEHR_ENGINEERING_PROGRESS_16.md), an HR officer
could redirect a reporting line to expose an employee's job, or suspend
a worker to interrupt recovery. Managers get a small set of current fields.
The database checks the reporting line again on every request. HR cannot
finish a termination. A different owner must confirm it while HR remains
eligible. Restoration ends sessions across companies, so repeated abuse
could disrupt unrelated work. Before launch, HR and security must test
alerts and disputes, protect history against operator tampering, and
agree on a retention period. Keep real employee data out of this build.

## Employee PDF risks

For [local documents](../EASEHR_ENGINEERING_PROGRESS_17.md), a stolen
session may expose files, HR may pick the wrong employee, or a PDF may
harm its reader. Recheck the member, company, document and fresh passkey
session after scanning. Test tampered content, missing scans and withdrawal
during download. The scanner sees plaintext. Its private socket, host
account and container image are part of the trust boundary. Before launch,
security must verify signature freshness, independent file sanitisation,
key rotation and protected audit copies. HR must define deletion deadlines
and how to respond if a file was downloaded by the wrong person.

## Leave balances and privacy

In the [local leave exercise](../EASEHR_ENGINEERING_PROGRESS_18.md), an
employee might submit two requests at once or send a false day count.
PostgreSQL counts working days, serialises company changes and reserves
pending days. Recheck the manager at decision time. Changing the reporting
line cancels pending requests. Test approval racing with withdrawal.

A dishonest HR officer could temporarily change a reporting line and
collude with the new manager. An owner could infer that someone used
a protected leave type by trying to lower an allowance. Dates alone
can also reveal sensitive information. Before release, security must
monitor unusual reassignment and policy changes, protect decision records
from operators and agree with HR on privacy and retention rules. Legal
review must cover local entitlements and late or disputed requests.

## Locations and attendance

A stolen owner session could change a branch address, move a whole
region or close a site. Check company ownership, reject circular moves
and preserve previous values. Site edits do not grant attendance rights.
Before linking locations to employee decisions, security and HR must
review the [attendance security model](../EASEHR_ATTENDANCE_SECURITY_MODEL.md)
and test the [scenario catalogue](../EASEHR_ATTENDANCE_SCENARIOS.md).

## Local account and company website (Phases 6.3–6.4)

The [account entry point](../../scripts/serve_accounts.py) has the MFA
database role. Keep it on the trusted local computer. It accepts a fixed
set of account and company operations. Recovery review stays separate.
The key enrollment endpoint checks the stored action before verifying
a proof. The employee recovery endpoint cannot open or approve a case.

The new screen and the earlier practice app share the same origin when
run in turn. Treat both as trusted code. A port is not a cookie boundary.
Close unused sessions, separate reviewer profiles, use fictional data and
keep other localhost services under your control. Do not publish either
app through a tunnel. Mailpit and the browser showing the enrollment
secret or backup codes are sensitive even during a demo.

Before deployment, define a dedicated HTTPS origin and relying party,
review session and CSRF controls under that topology, replace test mail
delivery, check real security keys and rehearse supervised recovery.

## Company access in multiple tabs

A user may sign out and another person may sign in while an old company
tab is open. Company requests include the session ID seen when that page
loaded. The server authenticates the cookie and compares the ID inside
the same database transaction before reading data or changing anything.
A session ID alone cannot authenticate a person. Reject a mismatch without
deleting the new session. The browser removes the old view on a 401.

Already displayed information can remain visible until another request
or the local timeout. Close tabs on shared devices. Do not rely on a page
timer for security. PostgreSQL enforces company membership, role, identity
and freshness for onboarding. A signed-in user may have less directory
access with a weaker login. Never infer full access from a job title.
The local postmaster simulation cannot establish legal company ownership.
