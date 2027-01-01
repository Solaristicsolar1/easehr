# Watch the recruitment agent draft a vacancy

Use [the Groq guide](EASEHR_ENGINEERING_PROGRESS_77.md) to set up .env.ai and
[the recruitment guide](WSL_LIVE_RECRUITMENT.md) for the HR account and company ID.
Stop the old launcher before rebuilding. Keep the same database and intake key.

```bash
cd ~/projects/easehr
git pull --ff-only origin fix/live-signup
(cd web && npm ci --ignore-scripts && npm run build)
docker compose up -d --wait postgres mailpit
uv run --locked python -m easehr.check_config ai --groq
bash scripts/start_recruitment.sh --groq YOUR-COMPANY-ID
```

Replace YOUR-COMPANY-ID with the UUID from your company dashboard.
Open [EaseHR](http://localhost:8765/) and sign in as HR with a passkey.
Choose your company, find **Draft a vacancy**, select **Groq** and click
**Use example**. Read the brief and confirm it is fictional. Click
**Generate draft** once. Each attempt can use provider quota.

## Read the Agent run panel

The first three rows come from LangGraph. The last row comes from the
server before it shows the result. A fast step may finish before the
browser redraws. You can still read its duration afterwards.

| Step | What happened | If it stops here |
| --- | --- | --- |
| Generate vacancy | The agent calls the draft_vacancy tool. | Check provider settings, connectivity and limits. |
| Validate fields | EaseHR checks the five required fields, lengths and allowed text. | Check the brief for missing or confusing details. |
| Prepare HR review | The agent hands the draft back for a human to check. | The handoff did not finish. No approval was granted. |
| Recheck access | EaseHR checks the session and HR permissions again. | Sign in again and check your role before trying another request. |

**Done** means the step finished. **Skipped** means the workflow stopped
before reaching that step. Times include work between server updates and
are rounded to milliseconds. They exclude connection setup. A lost connection
can interrupt the display. EaseHR does not automatically send the job again.

Check the preview against the original brief. A valid format cannot guarantee
accurate facts. Use **Edit generated draft** to correct details before submitting
for owner approval. No job is published by generating a draft.

## Follow the code

1. [The graph](../src/easehr/modules/organisations/recruitment_graph.py) calls
   a progress function when each node starts.
2. [The vacancy service](../src/easehr/modules/organisations/vacancy_drafts.py)
   checks permissions before the run and again before releasing the draft.
3. [The account server](../src/easehr/modules/authentication/passkey_app.py)
   sends one JSON line per update over the original request. Progress lines
   contain only a step name and elapsed milliseconds. Only a successful
   final line includes the private preview. Existing JSON clients still work.
4. [The reader](../web/src/draft-stream.ts) checks the order and timing.
   [The panel](../web/src/draft-run.tsx) shows the result. Changing the brief
   or provider clears it. The timeline is temporary and separate from the
   Agent Activity Centre.

## If passkey setup stopped after the agent panel update

In commit 7247b1d, the vacancy handler used the same Python name as the
passkey verification function. This caused an UnboundLocalError before the
server could check the credential. The fix calls passkeys.finish explicitly
and uses finish_preview for the separate vacancy operation.

Stop the old launcher with Ctrl+C. Pull fix/live-signup and run the same
launcher command again. This fix needs no database migration or web rebuild.
Open http://localhost:8765/ and start the interrupted step again. An old
challenge expires after three minutes. If you were adding your first passkey,
wait for a fresh authenticator code, then complete Register key and Verify key
with the same device. For sign-in, use your existing registered key.
Do not delete keys or reset your account to resolve this server error.
