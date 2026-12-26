# Phase 6.12C.6 — A supervisor watches policy reviews

Imagine HR submits a new safety rule at night. The company requires a
security reviewer to check it first. The supervisor spots the waiting draft
and recommends security review. When the reviewer signs, the supervisor
checks again and recommends a decision by the Root Owner. If the reviewer
loses permission before publication, the recommendation changes again.

Nobody gets a message. The recommendation appears in the policy library
for HR and the Root Owner. Only a person can approve, return or publish a
policy. The existing security review queue still works with monitoring off.

## Try it in WSL

1. Use the [WSL guide](WSL_LOCAL_TESTING.md) on `feat/event-supervisor`
   through migration `0049_policy_supervisor`. Use fictional records and
   separate HR, security reviewer and Root Owner accounts.
2. As Root Owner, open **Review file permissions**, enable **Company
   policies** and **Let the local supervisor check pending policies and
   recommend the next reviewer**. Save. This switch starts off for each
   company. Local search and Gemini can stay off.
3. Before submitting a draft, open the policy library, choose **Change
   approval route** and select the security reviewer followed by the Root
   Owner. Save the route. Finish any pending reviews first.
4. Have HR submit a new rule. In a second WSL terminal at the repository
   root, start the local worker.

   ```bash
   uv run --locked python -m easehr.modules.organisations.deadlines
   ```

5. As the owner, choose **Refresh policies**. An idle worker waits 30 seconds
   between checks. Look for **Policy supervisor** on the pending rule.
   If your passkey sign-in is over five minutes old, sign in again.
6. As the security reviewer, open **Review pending policies** and send
   the draft to the Root Owner. Refresh the owner's library after the next
   check. Open **View versions** and choose **Review impact**. Compare
   the proposed wording and employee counts before making a decision.
7. Try turning off the supervisor in file permissions. Refresh the library.
   The recommendation disappears and manual review remains available.

Use Ctrl+C to stop the worker. This stops other local tasks in that process
too, including report routing, contract reminders and leave deadlines.
The demo has no overnight service guarantee. The time shown is when the
recommendation changed. It does not tell you whether the worker is online.

## Read the code

The [worker](../src/easehr/modules/organisations/deadlines.py) polls
PostgreSQL. A pending version is the event record. It survives a restart.
The [supervisor](../src/easehr/modules/organisations/supervisor.py) routes
reports, contract deadlines and policy checks through different LangGraph
nodes. For policies it only sees four yes-or-no signals, in this order.

| Question | Recommendation |
| --- | --- |
| Has the proposed start passed or has the draft expired? | Return for new dates |
| Does the draft overlap another policy? | Check dates and audience |
| Has the previous signer lost authority? | Return for fresh review |
| Is an independent signature pending? | Security review |
| Otherwise | Root Owner review |

This step uses fixed rules and needs no model, API key, Redis or Celery.
The separate [impact review](EASEHR_ENGINEERING_PROGRESS_57.md) can use a
local model when a person opens it. The supervisor never reads draft text.

[PostgreSQL](../src/easehr/database/migrations/versions/0049_policy_supervisor.py)
locks one pending version at a time. A second worker skips a locked version.
The database checks the proposed next step and company permission version
again before saving. It keeps the latest recommendation, not a full audit
trail. When it no longer matches, the next library request hides it until
the worker catches up. Final approval always runs its own permission checks.

A check has a ten-second timeout. After five consecutive handled failures,
the policy loop pauses and logs a warning without case details. Other tasks
can continue. Check the database and restart the worker to resume.

**Practice question** — What happens if two workers see the same draft?
Look for the concurrent calls in [the tests](../tests/test_policy_library.py).
