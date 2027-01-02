# Where we left EaseHive HR

Read this when resuming work. Update the checkpoint, open work and tests
with each phase. Use the branch containing this file and check its latest
commit and CI before continuing.

- **Phase 1.1** — [Resend and the EaseHive HR name](EASEHR_ENGINEERING_PROGRESS_87.md). Live inbox verification pending. See the [roadmap](../DEVELOPMENT_ROADMAP.md).

- **Onboarding agent** — [Controls, policy retrieval, invitation links and logout](EASEHR_ENGINEERING_PROGRESS_86.md). Apply 0071_onboarding_agent and rebuild web. Local delivery only. Next, verify the owner and employee journey with a reviewer before hosted delivery.

- **Scoped permissions** — [Department and site limits, owner review and vacancy AI controls](EASEHR_ENGINEERING_PROGRESS_85.md). Apply 0070_scoped_tasks and rebuild web. Next, test with a real HR reviewer and add directory paging.

- **Workspace and permissions** — [Direct entry, separate founder sections and delegated tasks](EASEHR_ENGINEERING_PROGRESS_84.md). Apply 0069_company_access and rebuild web. Test with two accounts.

- **Current sign-in** — [Authenticator MFA and one company per founder](EASEHR_ENGINEERING_PROGRESS_83.md). Apply 0068_authenticator and rebuild web. This replaces earlier passkey guidance. Verify existing authenticator access and plan recovery for key-only accounts before rollout.

- **Founder dashboard** — [Navigation, company totals and access checks](EASEHR_ENGINEERING_PROGRESS_82.md). Rebuild the frontend. Next, test the owner and HR handoff with a real reviewer.

- **Founder access** — [MFA choices and the owner dashboard](EASEHR_ENGINEERING_PROGRESS_81.md). Historical sign-in choices have been retired.

- **Location foundation** — [5.12A company locations](EASEHR_ENGINEERING_PROGRESS_19.md),
  commit `4ae2542`. A company can organise its sites.
- **Completed review** — [6.0 backend and frontend API audit](EASEHR_ENGINEERING_PROGRESS_20.md).
  The email verification contract now describes success and error replies.
  Most features still run only in the local practice app.
- **Completed** — [6.1 frontend foundation](EASEHR_ENGINEERING_PROGRESS_21.md).
  The local site supports email verification in two themes. Sign-in remains separate.
- **Completed** — [6.2 workspace and reusable components](EASEHR_ENGINEERING_PROGRESS_22.md).
  The preview uses fictional records. It cannot approve real leave.
- **Completed** — [6.3 local accounts](EASEHR_ENGINEERING_PROGRESS_23.md).
  Registration, authenticator codes, passkeys, sessions and employee recovery
  run on localhost:8765. Reviewer actions still use the practice app.
- **Completed** — [6.4 company onboarding](EASEHR_ENGINEERING_PROGRESS_24.md).
  The signed-in account now opens a company picker, scoped directory,
  registration, positions, invitations and joining. Domain proof is local only.
- **Completed** — [6.5 company dashboards](EASEHR_ENGINEERING_PROGRESS_25.md).
  A selected company shows the directory, onboarding controls and leave
  information allowed for the signed-in role.
- **Completed** — [6.6 worker and contract history](EASEHR_ENGINEERING_PROGRESS_26.md).
  HR can record dated terms in the practice profile. Workers can read their
  history in the company dashboard. An end date does not change access.
- **Completed** — [6.7 documents and leave](EASEHR_ENGINEERING_PROGRESS_27.md).
  The local dashboard supports document sharing and withdrawal, leave requests,
  manager decisions and owner policy updates.
- **Completed** — [6.8 durable leave deadlines](EASEHR_ENGINEERING_PROGRESS_28.md).
  A leave request and its deadline are saved together. The local worker
  records overdue requests as expired and recovers interrupted work.
- **Completed** — [6.9 confidential reports](EASEHR_ENGINEERING_PROGRESS_29.md).
  A local LangGraph supervisor routes named reports to one chosen reviewer.
  Anonymous intake, on-call escalation and investigation follow-up are open.
- **Completed** — [6.10 contract reminders](EASEHR_ENGINEERING_PROGRESS_30.md).
  HR sees upcoming and overdue agreements. The Root Owner sees overdue items.
- **Completed** — [6.11A attendance setup](EASEHR_ENGINEERING_PROGRESS_31.md).
  A company starts with attendance off. HR can assign one arrangement
  per employee when enabled. This does not record attendance.
- **Completed** — [6.11B location groups and import preview](EASEHR_ENGINEERING_PROGRESS_32.md).
  Owners can group existing sites by code. CSV checks never create sites.
- **Completed** — [6.11C branch permissions](EASEHR_ENGINEERING_PROGRESS_33.md).
  HR grants individual sites to employees. The owner grants managers
  a read-only view of shared sites for direct reports. Grants expire in UTC.
- **Completed** — [6.11D company geofences](EASEHR_ENGINEERING_PROGRESS_34.md).
  Each owner can set company defaults and site overrides. Fictional point
  tests run locally. Live GPS collection stays off.
- **Completed** — [6.11E dated hybrid schedules](EASEHR_ENGINEERING_PROGRESS_35.md).
  HR can plan future office, remote, overnight and rest days. Employees
  can read their own seven-day plans. No automatic absences.
- **Completed** — [6.11F recurring shifts and company holidays](EASEHR_ENGINEERING_PROGRESS_36.md).
  HR can preview a weekly pattern for 2–12 weeks and publish eligible
  dates together. Scheduling holidays leave balances unchanged.
- **Completed** — [6.11G official duties](EASEHR_ENGINEERING_PROGRESS_37.md).
  Employees and direct managers can propose duties for one person.
  HR reviews each request. Schedules show approved overlaps separately.
  Attendance remains unverified.
- **Completed** — [6.11H partial annual leave](EASEHR_ENGINEERING_PROGRESS_38.md).
  Employees request time within a scheduled shift. The direct manager
  reviews it. Partial and whole days share the annual allowance.
- **Completed** — [6.11I team calendar](EASEHR_ENGINEERING_PROGRESS_39.md).
  Managers can check one week of plans and conflicts for their direct
  reports. Tests cover branch access, transfers, midnight, pagination,
  privacy, approved leave and the mobile manager view.
- **Completed** — [6.11J attendance keys](EASEHR_ENGINEERING_PROGRESS_40.md).
  Employees request approval for their sign-in key. HR checks the person
  and reference. Either can revoke. Tests cover wrong keys, replay,
  company boundaries, lost keys, expiry and the mobile approval flow.
- **Completed** — [6.11K practice clock](EASEHR_ENGINEERING_PROGRESS_41.md).
  A passkey signs each online action. The server checks plans and
  optional fictional geofence readings, then saves a timestamp.
  Tests cover replay, concurrency, remote work and changed approvals.
- **Completed** — [6.12A.1 integration settings and a private Gemini check](EASEHR_ENGINEERING_PROGRESS_42.md).
  The optional live command uses one fictional vacancy. Tests simulate
  the model, failures, redirects and secrets echoed by a provider.
  R2, Redis and Resend have configuration validation only.
- **Completed** — [6.12A.2 private Gemini vacancy drafting](EASEHR_ENGINEERING_PROGRESS_43.md).
  HR can preview fictional vacancies in enabled practice companies.
  Tests use a simulated provider. Live model compatibility needs a local check.
- **Completed** — [6.12A.3 recruitment tool permissions and limits](EASEHR_ENGINEERING_PROGRESS_44.md).
  Each authorised preview has one call, a deadline and a company boundary.
  A server setting pauses new runs. Publication and invitations stay blocked.
- **Completed** — [6.12A.4 LangGraph vacancy supervisor](EASEHR_ENGINEERING_PROGRESS_45.md).
  Drafting, validation and the HR handoff share a single call allowance
  and deadline. Only progress labels enter graph state.
- **Completed** — [6.12B.1 optional R2 storage for encrypted employee PDFs](EASEHR_ENGINEERING_PROGRESS_46.md).
  Local tests simulate the bucket. Existing PostgreSQL files stay in place.
- **Completed** — [6.12B.2 abandoned R2 upload review](EASEHR_ENGINEERING_PROGRESS_47.md).
  New PDF uploads have receipts. Opt-in cleanup protects linked documents,
  including expired and withdrawn records. Live conditional deletion needs verification.
- **Completed** — [6.12B.3 company file permissions](EASEHR_ENGINEERING_PROGRESS_48.md).
  Owners can save separate rules. Access checks use trusted metadata. Upload,
  reviewer assignment and photo consent workflows remain open.
- **Completed** — [6.12C.1 company policy library](EASEHR_ENGINEERING_PROGRESS_49.md).
  HR submits encrypted company-wide text. A separate Root Owner reviews each
  version. Employees read only the current approval. Text does not change balances.
- **Completed** — [6.12C.1B policy dates and restoration](EASEHR_ENGINEERING_PROGRESS_50.md).
  A company-wide version can start later, expire, or be restored through
  a new approval. The database uses UTC on each access. No background job
  is needed for a version to become readable.
- **Completed** — [6.12C.1C policy eligibility](EASEHR_ENGINEERING_PROGRESS_51.md).
  Match company, location, department, agreement and work arrangement.
  Block overlapping approvals for policies with the same topic code.
- **Completed** — [6.12C.1D policy review routes](EASEHR_ENGINEERING_PROGRESS_52.md).
  Companies can add a security review before owner approval and opt into
  time-limited emergency notices with a reason and incident reference.
- **Completed** — [6.12C.1E employee policy acknowledgements](EASEHR_ENGINEERING_PROGRESS_53.md).
  In-app reminders pause for approved leave. HR can check current receipts.
- **Completed** — [6.12C.2 policy passages and citations](EASEHR_ENGINEERING_PROGRESS_54.md).
  Search eligible current policy text by keyword and reopen the exact source.
- **Completed** — [6.12C.3 local embeddings and pgvector](EASEHR_ENGINEERING_PROGRESS_55.md).
  Optional English semantic search scores authorised passages in each request.
- **Completed** — [6.12C.4 cited policy answers](EASEHR_ENGINEERING_PROGRESS_56.md).
  Optional Gemini selection of a verified quote for fictional development data.
- **Completed** — [6.12C.5 policy change and impact review](EASEHR_ENGINEERING_PROGRESS_57.md).
  HR and Root Owners can compare a pending policy to the current rule,
  check coverage counts and review optional local model suggestions.
  Keep employee records, CVs and photos outside policy search.
- **Completed** — [6.12C.6 local policy event supervision](EASEHR_ENGINEERING_PROGRESS_58.md).
  Owners can enable automatic review recommendations. The worker rechecks
  pending versions and signer access. Publication still requires a human.
- **Completed** — [6.12C.7 Agent Activity Centre](EASEHR_ENGINEERING_PROGRESS_59.md).
  HR and Root Owners can open a private briefing of their current review queues.
- **Completed** — [6.12E.1 private vacancy review](EASEHR_ENGINEERING_PROGRESS_60.md).
  HR can submit a manual or edited AI draft. The Root Owner can return,
  approve or withdraw an exact version. Approval never publishes a vacancy.
- **Completed** — [6.12E.2 local careers portal](EASEHR_ENGINEERING_PROGRESS_61.md).
  Owners can publish an exact approved version. Company and job pages check
  withdrawal and expiry. Practice job pages include JSON-LD with indexing off.
- **Completed** — [6.12E.3 local candidate intake](EASEHR_ENGINEERING_PROGRESS_62.md).
  Owners choose requirements. The assigned HR author can review encrypted submissions.
- **Completed** — [6.12E.4 candidate email codes and optional cleanup](EASEHR_ENGINEERING_PROGRESS_63.md).
- **Completed** — [6.12E.5 local CV evidence review](EASEHR_ENGINEERING_PROGRESS_64.md).
- **Completed** — [6.12E.6 private reviews and interview approvals](EASEHR_ENGINEERING_PROGRESS_65.md).
- **Completed** — [6.12E.7 Mailpit interview delivery and retry history](EASEHR_ENGINEERING_PROGRESS_66.md).
- **Completed** — [6.12E.8 candidate replies and interview scheduling](EASEHR_ENGINEERING_PROGRESS_67.md).
- **Completed** — [6.12E.9 interview changes and local reminders](EASEHR_ENGINEERING_PROGRESS_68.md).
- **Completed** — [6.12E.10 private recruitment dashboard](EASEHR_ENGINEERING_PROGRESS_69.md).
- **Completed** — [6.12E.11 opt-in LangGraph recruitment monitoring](EASEHR_ENGINEERING_PROGRESS_70.md).
- **Completed** — [6.12E.12 recruitment history in the Agent Activity Centre](EASEHR_ENGINEERING_PROGRESS_71.md).
- **Completed** — [6.12E.13 repeatable recruitment rehearsal](EASEHR_ENGINEERING_PROGRESS_72.md).
- **Completed** — [First-time authenticator setup with a QR code and manual fallback](EASEHR_ENGINEERING_PROGRESS_73.md).
- **Completed** — [Workspace onboarding and duplicate signup protection](EASEHR_ENGINEERING_PROGRESS_74.md).
- **Completed** — [Owner and invited employee journeys, recovery kits and invitation security](EASEHR_ENGINEERING_PROGRESS_75.md).
- **Completed** — [Disposable interactive practice with three roles](EASEHR_ENGINEERING_PROGRESS_76.md).
- **Implemented** — [Groq for local HR vacancy drafting and a private graph check](EASEHR_ENGINEERING_PROGRESS_77.md). Verify live model access on WSL with a private key.
- **Implemented** — [Live vacancy drafting steps and access recheck](EASEHR_ENGINEERING_PROGRESS_78.md). Groq GPT-OSS 20B passed the WSL command-line check. Live browser verification on WSL remains open.
- **Implemented** — [Register a company with fresh MFA and domain confirmation](EASEHR_ENGINEERING_PROGRESS_79.md). Apply 0065_owner_registration and rebuild web. Privileged actions still require two device-bound keys.
- **Implemented** — [Personal inbox registration and a full local reset](EASEHR_ENGINEERING_PROGRESS_80.md). Apply 0066_personal_companies and rebuild web. Known personal providers skip the email choice. Other users can choose their inbox or the company postmaster. Rebuild web and restart the server together. No reset is needed to update the form. The directory now checks sign-in requirements before showing links to private records.
- **Next** — Collect feedback from the HR tester and plan the approved handoff into onboarding.
- **Deferred** — 6.11L breaks, visits and terminal options. Start with
  break start and end, preserve the original events and avoid double counting.
  Continue the [attendance plan](EASEHR_ATTENDANCE_ARCHITECTURE.md#delivery-sequence)
  with QR, terminal connectors, offline reconciliation, evidence and disputes.
  Group assignments, rest-day exceptions, travel time and notifications
  remain open alongside scoped HR delegation and split shifts.

## Open milestones

| Phase | Goal |
| --- | --- |
| 6.12A | Model integration, limited tools, LangChain and LangGraph orchestration |
| 6.12B–D | Private Cloudflare R2 storage, company policy retrieval with pgvector and isolated staging |
| 6.12E onward | Company-specific hiring workflows, careers portal, Google job markup and assisted MyJobMag submission |
| 6.13 | HR manager pilot with fictional records, safety tests and competition demo |
| Later | Finish attendance, LinkedIn, offboarding and remaining specialist workflows |

Prioritise a working recruitment journey. Include application intake,
candidate evidence, human selection, communication, interview booking
and the onboarding handoff. Keep hiring and access decisions with
authorised people. Test that one company cannot access another's
records, search results, agent state or publishing connections.
The local account server still requires localhost. Do not expose it
to pilot users. Worker health monitoring and a full activity history remain open.

Keep the [worker and agent requirements](EASEHR_AGENTIC_ARCHITECTURE.md)
when planning these milestones. Build one working flow at a time. For each,
review permissions, test success and failure, document what changed, then
commit, push the feature branch and verify CI. Use fictional data and free
tools for the demo. Keep production rollout separate.

## Design tools

The project includes [Impeccable 4.13.16](https://github.com/pbakaus/impeccable/tree/509ebf43a9540fce3ce67f904ce05768db76649d/.agents/skills/impeccable)
under `.agents/skills/impeccable`, with the upstream license and notice.
Open this repository in a fresh Codex session and use `$impeccable`.
The launcher verifies engine 0.1.51 against its pinned checksums on first
download. No automatic hook is installed. Review changes before updating.
