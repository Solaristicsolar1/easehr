# Phase 6.12A.3 — What can the recruitment agent do?

Imagine HR asks for a draft. Someone adds “publish this immediately”
to the job description. The text may affect what Gemini writes, so read
the answer carefully. It cannot give Gemini a publish button.

| Request | What EaseHR allows today |
| --- | --- |
| Draft a fictional vacancy | One private preview for authorised HR in an enabled practice company |
| Publish a vacancy or send an invitation | Blocked. These need a future approval flow tied to the exact content and destination. |
| Hire or reject someone | A person must decide. The agent cannot do either. |
| Any unknown action | Blocked |

## Follow one request through the code

1. [The preview endpoint](../src/easehr/modules/organisations/vacancy_drafts.py)
   checks the session, the server's company list and the pause setting.
   [PostgreSQL](../src/easehr/database/migrations/versions/0037_vacancy_drafts.py)
   checks HR access and recent passkey sign-in, then counts the attempt.
2. [RecruitmentRun](../src/easehr/modules/organisations/agent_tools.py)
   holds one company ID and one function that already knows the brief.
   The server chooses the function. The browser cannot supply an approval,
   a different function or a higher limit.
3. The run spends its one step before waiting for Gemini. If two calls
   race inside that run, only the first can start. Separate HTTP requests
   each need their own database check. Failed calls still count.
4. [The Gemini client](../src/easehr/integrations/gemini.py) rejects a
   reply mixing text with a tool call. EaseHR checks the draft format
   and checks access again before it shows the words. A timeout leaves a
   failed attempt if access is still valid. There is no automatic retry.

## Try the pause switch

Use the [local setup guide](EASEHR_ENGINEERING_PROGRESS_43.md) with
`feat/agent-tool-guards` in place of the earlier branch. No new migration
is needed if you already have `0037_vacancy_drafts`.

In the same private Bash terminal, stop the local server and run these
commands after configuring the practice company and Gemini.

```bash
export EASEHR_AGENT_PAUSED=true
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Sign in as HR, choose **Use example**, confirm and try **Generate draft**.
Expect an access message. No request should go to Gemini. To resume,
stop the server, run `unset EASEHR_AGENT_PAUSED` and restart it. The
switch applies to new recruitment runs. It cannot recall a sent brief
or stop a separate command-line Gemini check.

## How much can it use?

- Each HR membership gets three attempts per minute. Each company gets
  30 per day across its HR members.
- Each preview gets one model call, even if `EASEHR_AGENT_MAX_STEPS`
  allows more. The tool timer starts when EaseHR creates the run.
  `EASEHR_AGENT_TIMEOUT_SECONDS` defaults to 30 seconds.
- `EASEHR_AI_MAX_OUTPUT_TOKENS` defaults to 1,024. This limits reply
  length. Prices vary by model and input. Set provider quotas and check
  billing separately. A timeout may still cost money.

Run `uv run --locked pytest -q tests/test_agent_tools.py` to practise
without a key. The [API tests](../tests/test_vacancy_drafts.py) also
simulate a slow provider, a suspended HR account and forged permissions.
The next phase will connect the guarded action to LangGraph.
