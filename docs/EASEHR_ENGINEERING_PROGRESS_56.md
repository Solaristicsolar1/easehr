# Phase 6.12C.4 — Ask a question and check the policy

Imagine a handbook with a thousand pages. You ask, “What should I do with
the garden gate?” EaseHR finds the pages you can read. With your permission,
Gemini picks one sentence. EaseHR checks that the words appear in the cited
passage. You can open the source and read the rules around it.

A real quote can still be the wrong answer. For example, the next line might
say “Leave it open on delivery days.” Check the full policy before acting.
If the app asks you to check with HR, you need to contact HR yourself.

## Try it in WSL

Use a **fictional practice company**. Start with the [WSL guide](WSL_LOCAL_TESTING.md)
through migration 0047 and policy setup. Local search works without a Gemini key.
For the optional external step, check Google's data terms and pricing first.
Google may retain the text and the call may cost money.

In the terminal you use for the accounts server, stop that server with Ctrl+C.
Keep the existing database and document settings. Replace the model name and
company UUID below. Enter the key at the hidden prompt. Keep it out of chat,
screenshots, web settings and Git.

```bash
export EASEHR_ENVIRONMENT=development
export EASEHR_AI_PROVIDER=gemini
export EASEHR_AI_MODEL='gemini-replace-with-model-id'
export EASEHR_AI_POLICY_COMPANIES='["replace-with-company-uuid"]'
read -rsp 'Gemini key (hidden) ' EASEHR_GEMINI_API_KEY
echo
export EASEHR_GEMINI_API_KEY
uv run --locked python -m easehr.check_config ai
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

The configuration check validates settings locally. A successful live request
is still needed to confirm the key, model and provider quota.

1. Sign in as the owner with a fresh authenticator code. Open file permissions, enable
   policies, policy search and Gemini review, then save.
2. Have HR submit a policy called “Garden gate” with the text “Close the garden
   gate. Use the side door.” Have the owner approve it.
3. As an eligible reader, search for “garden” and choose **Find passages**.
   Read every title and passage. Try a full question with local meaning search
   if you installed the optional model.
4. Confirm the content is fictional and choose **Get a cited answer**.
   If Gemini picks “Close the garden gate.”, open the source and compare it.
5. Turn off Gemini in file permissions, reload the library and search again.
   The local results should still work and the Gemini button should disappear.
   After stopping the server, run `unset EASEHR_GEMINI_API_KEY EASEHR_AI_POLICY_COMPANIES`
   in that shell and restart without the optional settings.

## Follow the code

Read [policy_answers.py](../src/easehr/modules/organisations/policy_answers.py)
alongside [the tests](../tests/test_policy_answers.py). This is a small example
of retrieval-augmented generation (RAG). Search retrieves evidence first.
The model's job is limited to picking a quote.

- **LangChain** builds two messages. One gives the rules. The other holds the
  question and up to five numbered titles and passages. The app leaves out
  internal IDs and credentials from the prompt. Text itself may contain secrets.
  The filters catch some obvious patterns and cannot identify every secret.
- **LangGraph** runs three steps. `reserve` checks access and quota.
  `select_sentence` asks Gemini once. `release` checks access again and
  compares the reply to the cited text. The graph tracks status labels and
  saves no checkpoints. Gemini gets no tools to change company records.
- **PostgreSQL** checks company, reader and file access. The server repeats
  the search and compares the references with the preview. A changed permission
  version or withdrawn source blocks the reply. This cannot recall text already
  sent to Google.

The feature starts off, works only in development and requires a separate
company allowlist, owner permission and reader confirmation. Allow at least
three agent steps and keep the agent unpaused. Limits are three attempts per
person per company per minute and thirty per company per day. Failed calls can
consume quota. Invalid quotes and unsupported answers lead back to HR.

**Practice exercise** — In the grounding test, Gemini says “The gate is open.”
Find the line in `release` that rejects it. Then try a real sentence with the
wrong source number. Why should that fail too?
