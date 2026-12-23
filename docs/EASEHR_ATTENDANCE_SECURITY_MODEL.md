# Attendance security and privacy

## Current boundary for locations

The local app checks a recent passkey session, an active verified account
and the selected company's active Root Owner membership for each request.
PostgreSQL repeats the permission check. Web and mail accounts cannot
read or change the tables directly. The MFA service may call a restricted
function. A company code in a request is never proof of access.

Location changes and their history must commit together. Versions stop
a stale page from overwriting another edit. A parent must be active
and in the same company. A loop or an attempt to close a parent with
active children must fail. The app records business sites only. Do not
enter home addresses, private travel plans or employee names.

The database operator can still change records. A stolen owner session
could change site details. Before any site change grants attendance access,
add independent approval, alerts and a protected audit copy. Review data
retention with HR. Test restore procedures and access revocation.

## Current boundary for attendance setup

[Phase 6.11A](EASEHR_ENGINEERING_PROGRESS_31.md) uses the account cookie
and matching session ID. A fresh owner session can change the company
policy. HR can look up a site by code and record an employee arrangement.
Both privileged roles need a session backed by the pair of registered
device-bound keys. An employee can see only their own setup.

Company and location edits share a database lock with assignment writes.
If the site or policy changed after HR loaded it, the save fails. Old
assignments stay in history. Review flags are calculated when the page
asks for the record. An already open page may show an older answer.

HR has company-wide scope. An incorrect or dishonest assignment is
still possible. A record here must never count as proof of attendance.
Before enabling clocks, add branch scope, effective dates, approval
rules and a way for employees to challenge mistakes.

## Location groups and import preview

Only a recent, verified Root Owner session with the registered key pair
can use the dashboard's location group API. Each query uses the selected
company. A code used only in another company looks like an unknown code.
CSV checks accept a bounded list and never create location records.
Each group save checks all codes under the same company lock used for
site edits. The app stores a versioned snapshot of the list.

A snapshot can go stale after saving. It is never evidence of permission
to work at a site. Before any future group-based grant, require a separate
decision on which sites and workers it affects. Recheck live site status
and permissions on use. An owner account could still save the wrong group.
Keep bulk creation separate and require review before enabling it.

## Site permissions

The Root Owner assigns manager scope. HR assigns employee sites.
An active manager can read only the intersection of their own sites
and a direct report's sites, ending at the earlier expiry. Self-service
and manager reads omit internal versions. Existing directory, leave
and HR permissions are unchanged.

The database serializes writes with site edits, checks the membership
and site versions and uses the latest event before evaluating expiry.
This prevents an older permission resurfacing after removal. A membership
change rotates the identifier used for grants. Closed or edited sites
need fresh grants. Check again at the time of any future action.

A compromised HR session can still assign incorrect sites. Before using
these records for live clocks, add branch-level HR restrictions, independent
approval and notification. A cached screen cannot authorize an action.

## Company geofences

Only the selected company's active Root Owner with a fresh, device-bound
session can load or save settings. The database checks the current site
version and the company's configuration version. A site code shared by
two companies cannot link their settings. A disabled switch preserves
configuration. Site edits invalidate the old circle.

The simulator uses fictional points in browser memory. Its output is
untrusted. No clock, payroll process or attendance record consumes it.
A site centre is stored in history, so avoid personal addresses. Require
independent review of boundary changes before live use. A dishonest owner
could choose a very wide radius. GPS errors are estimates and locations
can be falsified. Future clocks must independently check current policy,
site permissions, evidence and an accessible alternative.

## Dated schedules

The database checks a fresh session and the active company membership
on every request. Only HR with a device-bound pair can edit a future
plan. Employees can read their own schedule. A direct manager's existing
site permissions do not grant access to a worker's full schedule.

Changes share the company lock with site and leave edits. Each local
date has a version, including cleared dates. A stale employment identifier
blocks a save. Review flags are calculated on load. The warning never
includes leave categories. HR can still see a conflict and infer that
someone is unavailable. Avoid including the reason in a team calendar.

Time-zone rules can change. Recheck future UTC instants after time-zone
database updates. Future attendance decisions must recheck site access,
employment, current leave and exceptions at the time of work.

## Calendar and recurring schedules

HR can change scheduling holidays for the whole selected company.
Keep holiday authority separate from changes to leave allowances.
Scheduling also observes the latest leave-policy holidays. Each date
has its own version to prevent stale calendar changes.

The browser sends the preview back with the plan. This comparison
detects stale input. It cannot prove that someone reviewed the dates.
The database checks fresh HR access, employer, employee, permissions,
overlaps, leave and holidays again under the company lock. An error
during publishing rolls the batch back. The database keeps the author
and time of each saved date. No employee location evidence is collected.

One HR account can still affect many people by changing a holiday.
Require independent review and alerts before production rollout. Adding
a holiday flags existing shifts for review on reload. It does not cancel
them or notify workers automatically.

## Official duties

Employees can propose their own duty. Managers can propose for direct
reports. Only separate HR accounts can decide. The database checks the
employee, reporting line, requester and company again on approval. A
change in the employee's membership identifier for site permissions
removes earlier duties from the active view. Keep the history for review.

A company lock serializes proposals and decisions with calendar changes.
The request, decision and any cancellation retain actor IDs and times.
The current schedule shows approved intersections only. A later conflict
flags the duty for review. The employee's leave category stays private.

A manager and reviewer could still collude. A retrospective request
needs independent verification. This demo records expected evidence
only. Before production, add a protected evidence workflow, review
of unusual patterns and a route for challenging incorrect assignments.
Do not treat a duty as proof of attendance, overtime or site access.

## Partial annual leave

The server uses a saved shift version and the current policy. It derives
elapsed minutes in UTC and reserves the fraction against the employee's
annual balance. Company-level locking protects both whole and partial
requests from concurrent spending. Only the employee can withdraw.
Approval checks the current direct manager, registered key pair, site
permission, employment, policy, holiday and competing time blocks again.

Expired requests are identified when reading records and checking
balances. No separate worker updates their stored pending state.
Approved and pending blocks protect the shift against replacement.
Schedules expose approved times without a reason. Restrict these times
to authorised planners. The manager can infer annual leave because
this is the only supported partial category. Avoid collecting medical
details. Before production, add correction and escalation paths for
disputed approvals and changes to the underlying work calendar.

## Rules for future attendance work

| Risk | Control and release test |
| --- | --- |
| Cross-company or cross-branch access | Check company, assignment, effective date and branch scope on every request. Try copied IDs and revoked grants |
| False duty or collusion | No self-approval. Require independent review for sensitive, retrospective or bulk changes. Record who acted and why |
| Fake location or shared QR | Short-lived challenge, replay protection, device evidence and an accessible fallback. GPS is supporting evidence |
| Biometric exposure | Match on approved terminals. Accept authenticated events without raw fingerprints or face templates. Test a lost device |
| Offline replay or tampering | Use unique event IDs, authenticated device identity, sequence checks and receipt times. Quarantine conflicting replays |
| Employee surveillance | Collect only necessary evidence at attendance time. Prefer site and decision over precise coordinates. No continuous tracking by default |
| Leaked health or training details | Separate team availability from restricted evidence. Test exports, logs and revoked access |
| Mass changes or emergency overrides | Preview impact, require approval, limit scope and expiry, notify affected people and restore previous policy |
| Double pay or missing wages | Reconcile intervals once. Protect closed periods. Require corrections with original evidence and human review |
| Scanner, network or policy failure | Deny unverified access, keep the case pending and provide an alternative reporting route. No automatic penalty |

AI may flag an inconsistency for a person to investigate. It must never
grant access, approve itself, change wages or decide discipline. Treat
uploaded instructions as data. Include repeated events, concurrent
changes, outages, privacy review and realistic load tests in every release.

## Team calendar

[Phase 6.11I](EASEHR_ENGINEERING_PROGRESS_39.md) reads one database
snapshot per page. The server checks the account cookie and matching
session ID. PostgreSQL requires a fresh session backed by a registered
key pair, a verified active manager and an active verified Root Owner.
The manager cannot supply a list of employees. The database finds active
verified direct reports in that company again on every page.

Only the newest schedule entry for each local date counts. A cleared
shift stays cleared. Shifts and duties must match the employee's current
assignment. Office shifts also require current permissions for both
people at the same active site through the end of the shift. The worker's
grant version must still match the plan. Hidden shifts are removed
before splitting time blocks so their boundaries cannot reveal hours.

The calendar returns names, dates, UTC times, broad labels, review flags
and a membership cursor when another page exists. Leave and duty types,
balances, proof and branch details stay out. A manager may still infer
a reason from timing or information learned elsewhere. Existing leave
and duty screens have their own permissions. An open page or screenshot
can outlive a transfer. Reload before acting and keep screens private.

## Attendance keys

[Phase 6.11J](EASEHR_ENGINEERING_PROGRESS_40.md) binds a request to
the internal passkey ID saved after successful WebAuthn login. Older
sessions without that ID cannot register a key. The employee needs a
recent device-bound login and two registered non-syncable credentials.
These credentials could live on the same authenticator. A roaming
security key can be used on another computer. No hardware attestation,
managed-device check, fingerprint template or GPS reading is involved.

The database limits a company membership to one current request or
approval. HR uses a fresh privileged session and an employee-provided
reference. The reference expires after 15 minutes. It helps match the
request but cannot verify someone's identity. HR must use a separate
trusted channel. Do not log request bodies. Approval, request and
revocation use a company lock, a version check and an append-only event
history for application roles. The database operator remains trusted.

An assignment revision, a changed employment epoch, disabled attendance,
an exemption, a stale site or loss of the approved credential prevents
active use. If only a spare disappears, the remaining approved credential
can become eligible again when a second key is added. Explicit revocation
blocks that credential permanently for that membership. HR and the
employee can revoke even with attendance off. Account key removal is a
separate operation. A new credential on the same hardware is a new key.

A stolen fresh session can request a key or disrupt access by revoking
one. A careless reviewer can be fooled. Before production, require a
fresh action-specific proof, independent alerts, protected audit storage
and a tested incident process. Each future clock event must verify its
own single-use challenge, action, company, actor, current approval and
work rules in the write transaction. Never accept a status shown by the
browser as proof. Keep accessible alternatives for people without keys.

## Online practice clock

[Phase 6.11K](EASEHR_ENGINEERING_PROGRESS_41.md) uses the local account
service. All requests require a same-origin session, matching session ID,
recent login and current employee membership. Company, employee and
signer are checked on the server. Each worker can read up to ten of
their own recent times and directions. Reading history does not require
the approved key. The clock write does.

A start creates a random 32-byte WebAuthn challenge valid for 60 seconds.
The authenticated session stores one pending challenge with the company,
direction, event sequence and plan. A new start replaces it. Finishing
consumes the pending challenge under the user lock. The service checks
the approved login credential, relying party, origin, signature, user
verification and counter. PostgreSQL checks the expected plan again
under the company lock. The clock table accepts alternating directions
with unique sequence numbers. A delayed response cannot silently turn
a start into a finish. The event uses database time.

The MFA service is trusted to check signatures. Web, mail and MFA database
roles have no direct clock table access. A compromised MFA service could
invoke its database functions. A database operator could alter history.
Protect service credentials and export independent audit copies before
production. No credentials, client timestamps or raw employee coordinates
are stored in clock events. Do not log HTTP bodies or database parameters.

The latest assignment, key approval and active account are required on
both actions. Starts check current shifts or approved duties, rest, leave
and holidays. A recorded agreement constrains the local start date.
Missing agreements are allowed in this demo. Overnight shifts use their
original start date. A clock-out can close an open start outside the
shift without collecting another position. If the assignment or key
becomes invalid, arrange supervised review. An open start never implies
unlimited paid hours.

When geofencing is enabled, the server checks a manually entered test
point against current boundaries and the scheduled site grant. It refuses
ambiguous or uncertain readings. The passkey authenticates the action.
It cannot establish the truth of a typed point. An authorised person
could try invented readings repeatedly. The shared local rate limit
does not solve that risk. Live location, terminal attestation, offline
receipts, corrections, exceptional hours and payroll remain outside
this demo. Do not use these records for discipline or pay.
