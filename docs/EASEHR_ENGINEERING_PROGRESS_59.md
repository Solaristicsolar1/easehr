# Phase 6.12C.7 — Agent Activity Centre

Imagine you are the HR reviewer at Green Farm. A worker sent you a private
report, one contract is overdue and a new policy needs a signature. Where
do you start? Open the morning briefing. It puts priority reports first,
then overdue contracts and blocked policies. Each **Review** button takes
you to the right section on the same page.

## Try the demo on WSL

1. Follow the [WSL guide](WSL_LOCAL_TESTING.md) on `feat/agent-activity`
   through migration `0050_agent_activity`. Use fictional records.
2. Start the [supervisor](EASEHR_ENGINEERING_PROGRESS_58.md) in a second
   terminal from the repository root.

   ```bash
   uv run --locked python -m easehr.modules.organisations.deadlines
   ```

3. Have the Root Owner enable company policies and local policy monitoring.
   Ask HR to submit a policy. Sign in with a fresh passkey, open the company,
   find **Agent Activity Centre** and choose **Open morning briefing**.
4. Choose **Refresh briefing** after the next worker check. An idle worker
   waits 30 seconds. A draft counted as waiting should move to a recommendation.
   Choose **Review** beside policy recommendations. Open the policy library,
   view versions and review the impact before a person decides.
5. For a second example, submit a [fictional private report](EASEHR_ENGINEERING_PROGRESS_29.md)
   addressed to HR. Once routed, the assigned reviewer can see the count.
   Compare the Root Owner's briefing. The private report count is absent.
6. Try a [contract reminder](EASEHR_ENGINEERING_PROGRESS_30.md). HR sees
   upcoming and overdue reminders. The Root Owner sees overdue reminders only.

## What the numbers mean

| Queue | What happened | What a person does next |
| --- | --- | --- |
| Reports | The supervisor routed a priority or routine report to you | Open your reviewer inbox and read it before acknowledging |
| Contracts | The worker flagged a dated agreement for review | Check its history and agree on next steps with the worker |
| Policies | The supervisor recommended corrections or a reviewer | Check the draft, audience and dates before deciding |

A waiting policy has no current recommendation. A blank queue does not prove
the worker is running. The time shown is when you requested this snapshot.
This is an on-demand briefing of current work. It does not send a daily
email, keep a full activity history or make decisions. No model key is needed.

## How privacy works

[PostgreSQL](../src/easehr/database/migrations/versions/0050_agent_activity.py)
checks the company, role and recent passkey session. HR and Root Owners can
open this briefing. Other reviewers use their own authorised inboxes. The
server omits unavailable sections. It returns counts without names, messages,
policy titles or ticket numbers. Even small counts can be sensitive.

[The screen](../web/src/agent-activity.tsx) keeps the briefing closed until
you open it. Choose **Hide briefing** before sharing your screen. It also hides
after one minute or when the tab goes into the background. Other sections
of the dashboard have their own controls. Refresh to see permission changes.
Each review action checks access again.

**Practice question** — If two reviewers each have one private report, how
many should appear in the first reviewer's briefing? Look at the checks for
both reviewer and recipient in [the test](../tests/test_complaints.py).
