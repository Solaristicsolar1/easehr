# How EaseHR should understand a working day

Ada normally works in Lagos. On Tuesday the company sends her to training
in Abuja. No Lagos clock-in is expected during that training. If attendance
at the course needs proof and the register is late, her record should say
**Pending review**. Keep her annual leave and pay unchanged.

## What exists now

[Phase 5.12A](EASEHR_ENGINEERING_PROGRESS_19.md) adds an optional company
location tree to the local app. A remote company can leave it empty.
Creating an office does not turn on attendance, collect GPS, change
[leave](EASEHR_ENGINEERING_PROGRESS_18.md) or affect pay. [Phase 6.11A](EASEHR_ENGINEERING_PROGRESS_31.md)
adds the company switch and individual work arrangements. [Phase 6.11B](EASEHR_ENGINEERING_PROGRESS_32.md)
adds saved groups and a read-only CSV preview. Groups have no effect on
worker permission or attendance.
[Phase 6.11C](EASEHR_ENGINEERING_PROGRESS_33.md) adds separate, expiring
site permissions. A manager sees only the sites shared with a direct
report. These records do not establish presence.
[Phase 6.11D](EASEHR_ENGINEERING_PROGRESS_34.md) adds independent
company defaults, site-specific boundaries and a browser simulator.
Live location collection remains off.
[Phase 6.11E](EASEHR_ENGINEERING_PROGRESS_35.md) adds individual dated
work plans, overnight shifts and rest days. Schedules remain separate
from attendance enforcement.
[Phase 6.11F](EASEHR_ENGINEERING_PROGRESS_36.md) adds weekly patterns,
company scheduling holidays and conflict previews. Published dates
remain individual plans.
[Phase 6.11G](EASEHR_ENGINEERING_PROGRESS_37.md) adds individual duty
requests and HR decisions. An approved period appears alongside each
overlapping shift. Evidence verification is still open.
[Phase 6.11H](EASEHR_ENGINEERING_PROGRESS_38.md) adds partial annual
leave within one scheduled shift. Approved intervals appear separately
from the original plan.
[Phase 6.11I](EASEHR_ENGINEERING_PROGRESS_39.md) gives direct managers a
seven-day UTC calendar of visible plans and approved exceptions. Each
time block has one main label and a separate review flag.
[Phase 6.11J](EASEHR_ENGINEERING_PROGRESS_40.md) lets HR approve one
device-bound account key per employee membership. A replacement needs
a new decision. Approval alone cannot record work.
[Phase 6.11K](EASEHR_ENGINEERING_PROGRESS_41.md) records online practice
clock-ins and clock-outs. Each action requires an approved passkey and
a fresh challenge. The server can check fictional points at a scheduled
office. There is no live GPS capture or automated payroll decision.
The rest of this guide describes the design for future phases.

## Keep six questions separate

| Question | What to keep |
| --- | --- |
| Was work expected? | Employment dates, shift, rest days, holidays and approved leave |
| What was planned? | Time blocks for work, breaks, travel, training and other duties |
| Where was it allowed? | Primary branch, authorised sites, remote days and temporary exceptions |
| What actually happened? | Original clock, visit and verification events with source and time |
| Who confirmed it? | Request, independent decision, evidence reference and correction history |
| What time counts for pay? | Reviewed working time, paid time, leave and overtime as separate values |

A company can use locations, leave and payroll without a clock. Attendance
starts off. Turning it off stops future attendance obligations, reminders
and automatic flags. Keep prior decisions under the retention policy.

## How policies should fit together

1. Choose a company and effective date. Use the employee's assignment
   on that date. Never use another company's rules.
2. Start with company rules, then apply branch, department, job and
   individual rules in that order. Allow mandatory, optional and exempt
   groups. A narrower rule can change only settings delegated to it.
3. Apply approved, time-limited exceptions. Preserve security, accessibility
   and legal requirements. Stop conflicting rules at the same priority for
   human review. Preview affected people before publishing a new version.
4. Split time at changes in duty, location, break or policy. Use start
   inclusive and end exclusive so adjacent blocks do not double count.
   Store instants in UTC plus the original time zone and local date.
   Keep a night shift together across midnight. Review ambiguous or
   missing local times during clock changes.
5. Compare expected blocks with evidence. Preserve overlapping facts
   such as a holiday and official travel. Count each minute once per
   time measure. Route conflicts and missing evidence to review.
6. A correction adds a new decision linked to the original. Reconcile
   leave and overtime separately. After payroll closes, require an
   authorised adjustment. No automatic fine, pay cut or discipline.

## Official duties

Managers may assign one person or a group. Employees may also request
confirmation after verbal instructions. Capture the purpose, start and
end, site or remote arrangement, approver and required evidence. Track
travel separately. Support full days, partial days and multiple days.
Check each person for conflicts before a group assignment takes effect.
Keep declined or conflicting entries visible to the organiser.

An approved assignment changes where someone is expected to be. A
separate confirmation can show whether they attended. Accept evidence
suited to the activity, such as an instructor register, manager confirmation
or restricted certificate. Keep sensitive documents out of team calendars.
Custom activity names map to controlled behaviours. Never execute customer
code. Unrecognised activities go to review.

## Delivery sequence

| Phase | Work |
| --- | --- |
| A | Locations and hierarchy |
| B–C | Groups, import preview, employee assignments, scoped access and geofences |
| D–F | Optional policies, custom activities, hybrid schedules and calendars |
| G–I | Official duties, partial leave, shared calendar and conflicts |
| J–L | Trusted devices, clocks, breaks, visits, QR and terminal connectors |
| M–O | Offline reconciliation, emergency exceptions, disputes and corrections |
| P–S | Overtime, payroll review, analytics, scale and security testing |

Use the [scenario catalogue](EASEHR_ATTENDANCE_SCENARIOS.md) and
[security model](EASEHR_ATTENDANCE_SECURITY_MODEL.md) at each stage.
