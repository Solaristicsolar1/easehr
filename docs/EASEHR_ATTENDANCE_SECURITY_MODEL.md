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
