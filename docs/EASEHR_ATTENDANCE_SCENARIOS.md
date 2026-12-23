# Attendance scenarios and expected outcomes

Use these examples to design tests. Only the first table describes
Phase 5.12A. The other tables describe planned behaviour. Add a case
whenever a new situation is discovered. Keep real employee data out of tests.

## Company locations

| Case | Expected result |
| --- | --- |
| L01 Remote company has no branches | Empty list, no attendance checks |
| L02 Two companies use the same office code | Separate records. A parent must belong to the selected company |
| L03 Lagos contains Ikeja. Someone puts Lagos under Ikeja | Refuse the loop and preserve the old tree |
| L04 Owner closes a region with open branches | Move or close the branches first |
| L05 Owner reopens a branch under a closed region | Reopen its parent first |
| L06 Two owners' browser tabs save different edits | Accept one version. Refuse the stale edit |
| L07 Hundreds of branches share similar names | Search by code or name, page through results and confirm the company |
| L08 A former owner reuses an open page | Recheck access on every operation |

## Work outside the office

| Case | Expected result |
| --- | --- |
| D01 Company sends Ada to a course | Replace office expectation for that period. Track proof separately |
| D02 Director orders an errand by phone | Request retrospective confirmation. Preserve the missing clock and explanation |
| D03 Work 8–10, bank errand 10–1, lunch 1–2, work 2–5 | Eight work hours if the errand qualifies. Count lunch once as a break |
| D04 Travel on a Saturday for Monday training | Keep travel and rest-day facts. Review compensation separately |
| D05 Group retreat includes people on leave | Show each conflict. Keep leave until an approved adjustment |
| D06 Online course has a delayed attendance register | Await evidence. Do not mark absent automatically |
| D07 Employee visits four customers | Record visits inside one work period without duplicating hours |
| D08 New activity has no matching rule | Preserve facts, request a decision and add a regression test |
| D09 Temporary secondment ends | Expire site permissions and restore the previous schedule |
| D10 Court appearance, examination, medical or family emergency | Distinguish company duty from personal or protected absence. Restrict details |

## Calendar, devices and recovery

| Case | Expected result |
| --- | --- |
| C01 Attendance disabled or worker exempt | No missing clocks, reminders or payroll dependency |
| C02 Hybrid employee works from home on an office day | Check an approved exception or request review |
| C03 Two floors share a GPS boundary | Use a site-specific terminal or other proof. Do not guess |
| C04 Phone lost, inaccessible reader or inaccurate GPS | Offer accessible alternative evidence or supervised review |
| C05 Offline terminal retries a delayed clock | Check origin and sequence. Apply once and retain both timestamps |
| C06 Overnight shift crosses a time change or year boundary | Keep one shift and calculate elapsed time from UTC instants |
| C07 Missing clock-out | Request a correction. Never assume an entire night of work |
| C08 Flood closes one region | Apply an expiring local exception. Leave other regions and approved leave alone |
| C09 New hire, transfer, suspension or departure | Apply effective dates and preserve earlier records |
| C10 Recall during approved leave | Flag overlap. Authorise changes to leave and pay independently |
| C11 Two cities at once or a shared QR code | Seek evidence and human review. No automatic accusation |
| C12 Manager absent or reviewing their own request | Require a separate authorised substitute with an expiry |
| C13 Dispute after payroll closes | Keep the original period locked and create a reviewed adjustment |
| C14 Device at a closed site submits a late event | Check eligibility at event time and receipt. Quarantine uncertainty |
| C15 Employee works for two subsidiaries | Keep schedules, authorisations and evidence separate |
| C16 On-call employee responds to a weekend emergency | Record standby and call-out time separately and review applicable rules |

## Online practice checks in 6.11K

| Case | Expected result |
| --- | --- |
| K01 Two copies of the same signed clock arrive together | Save one event. Refresh recent records before retrying |
| K02 HR approves a duty while the employee signs a remote start | Reject the old plan. Check the new duty and sign again |
| K03 The passkey is revoked while the prompt is open | Refuse the write. Use supervised review |
| K04 A shift ends before clock-out | Allow a verified finish with a current key and assignment |
| K05 A response is lost after clock-out | The employee can see their recent records even after the shift ends |
| K06 A location reading touches the edge of a branch | Refuse the simulated start. Do not infer misconduct |
