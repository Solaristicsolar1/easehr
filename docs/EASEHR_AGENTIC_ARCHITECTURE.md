# Worker history and event-driven HR assistance

The [checkpoint](PROJECT_STATUS.md) tracks delivery. The [first supervisor](EASEHR_ENGINEERING_PROGRESS_29.md) routes named reports using fixed rules. The broader agent design below includes future work.

## Private vacancy drafting today

[Phase 6.12A.2](EASEHR_ENGINEERING_PROGRESS_43.md) makes one structured
Gemini call from the local HR screen. The server checks company access
and reserves quota in PostgreSQL, releases the transaction, then calls
Gemini. It validates the reply and checks the session and membership
again before returning plain text for review. The model has no tools,
policy search or publishing rights. The [server tool policy](EASEHR_ENGINEERING_PROGRESS_44.md)
allows one draft per authorised run, blocks other actions and discards late replies.
The [recruitment graph](EASEHR_ENGINEERING_PROGRESS_45.md) routes a valid reply
to HR review. Each run has private temporary data, a shared deadline across
nodes and no saved checkpoint. Access checks stay outside the graph.

## Company policy sources

The [policy library](EASEHR_ENGINEERING_PROGRESS_49.md) records human approvals.
Only the current approved version may be a search source. Require both
company search permission and the signed-in reader’s access before ranking.
Recheck before sending any text to a model and again before displaying an
answer. Cite the policy ID and version. Withdrawn or replaced sources must
stop qualifying even if an index has not yet caught up. Search and answer
generation remain future work.

## Policy changes and future retrieval

[Effective dates](EASEHR_ENGINEERING_PROGRESS_50.md) govern which approved
version a reader can use now. Never use the stored approval status alone.
A future search must apply company access, the policy window, audience
and explicit search permission before exposing text. Check the same
version again before answering, including after an overnight change.

The following scenarios are planned work.

- Re-evaluate eligibility after a transfer, promotion, change of agreement,
  relocation or termination. Consider country, department, work site and
  remote arrangements. Ask HR to resolve contradictory policies.
- For historical questions, check current authority to view history and
  the agreement in force on the requested date. Never let a date bypass
  current permissions. Preserve versions under legal hold.
- Track translations against their approved source. Review changes after
  mergers without merging tenant data automatically.
- Report affected people and possible conflicts to an authorised reviewer.
  Keep pay, contractual rights and balance adjustments under human control.

## Who works here?

A person can be an employee today and work on a separate contract later.
A six-month employee and an independent contractor may both have end dates.
Keep a dated record of each agreement and who employs the person. Keep
account permissions separate from the agreement.

Record relationship (employee, contractor or agency worker), duration,
schedule, work location, pay basis, applicable jurisdiction, probation,
notice and benefits separately. Keep changes with start and end dates.
Have qualified people check legal rights. A label alone cannot remove them.
Support renewal, conversion, transfer and rehire without erasing history.

Distinguish a temporary furlough from redundancy, resignation, retirement,
dismissal, death in service and contract expiry. If a date arrives without
a decision, flag it for review and enforce any existing access expiry.
Never silently renew access or infer that someone was fired.

For a layoff, authorised people decide who is affected, check local rules,
approve dates and handle conversations. Only then can the system prepare
handover, equipment, final pay, benefits, records and access checklists.
Pause pending tasks if the decision changes. Keep complaints out of
selection decisions.

## A complaint arrives at midnight

1. Accept reports through a designated channel. No background surveillance.
   If someone asks for help in an approved shared space, offer a private
   reporting link without repeating their story or naming anyone.
2. Explain who can see a report. Offer a separate anonymous path with a
   private tracking code. Verify identity before sharing personal records.
3. Save the report and a pending event together in PostgreSQL. Give a
   receipt only after saving. Keep sensitive text out of the event queue.
4. Give urgent safety instructions immediately. Route emergencies by fixed
   rules to the on-call person and escalate if nobody acknowledges in time.
   This path must work without a model. Offer a direct emergency contact
   even when intake is down. Exclude implicated reviewers and provide an
   independent reporting route.
5. For routine reports, the agent may ask for missing information, look
   up approved company policy, prepare a summary and track a deadline.
   A pay complaint stays open until a person verifies the outcome.
6. Show authorised reviewers a private queue and a minimal morning summary.
   Count confirmed actions only. Let the reporter request human review.

## How the work continues

A worker reads pending events, sends job IDs through Redis to Celery and
checks for missed deadlines on a schedule. PostgreSQL keeps the durable
record. Use unique event and action IDs to prevent repeat effects. Verify
delivery before marking work complete. Retry within limits and send
unresolved failures to a human queue. Test a crash after sending and
before recording the result. Reconcile uncertain outcomes before retrying.

LangGraph can save progress, wait for approval and resume. LangChain can
provide structured calls to approved tools and policy lookup. Start with
fictional cases and a free local model or test double. A sleeping demo
server cannot guarantee overnight coverage. Show the worker's last check
and overdue tasks. Never promise continuous service without monitoring
and staffed escalation.

## Who may act?

| Authority | Examples |
| --- | --- |
| Automatic when enabled | Receipt, private ticket, approved routing, reminders |
| Prepare for review | Draft replies, contract checklists, policy summaries |
| Require explicit approval | Send a reviewed letter to its approved recipient |
| Human decision only | Complaint findings, hiring, layoffs, discipline, pay, termination, access grants and MFA resets |

A company can reduce automation. It cannot override the human-only rules.
Give each agent its own limited identity. Check company, case, purpose and
allowed tools at every step. Block unknown actions by default. Bind approval
to the exact action, content, recipient, approver and expiry. Recheck when
resuming and reject changed, revoked or reused approvals. No self-approval.

Treat uploaded files and messages as untrusted input. Never let them grant
permissions. No direct model access to SQL, credentials or unrestricted
network calls. Restrict policy searches by company and permission before
retrieval. Protect stored case details and checkpoints, limit retention and
record action IDs, outcomes and reviewers without raw complaints in logs.
Limit steps, time and spending. Provide a stop switch and manual fallback.

Before enabling automation, simulate duplicate events, a missing reviewer,
an accused manager, an expired approval, cross-company access, malicious
instructions inside a document and an unavailable model. Verify each
denial or escalation in the audit history.
