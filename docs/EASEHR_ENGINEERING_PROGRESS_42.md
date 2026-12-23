# Phase 6.12A.1 — Test AI settings without sharing your key

Imagine a locked door. The first check asks whether you brought a key.
The second actually tries it. You decide when the second check runs.

The checker runs in your terminal. It does not create a public endpoint.
It needs no database, Docker, employee data or browser login. Keep the
existing local practice server private. The HR manager should eventually
get an account on a separate staging site, never a copy of your keys.

## Try the offline check

On your own computer, inside the repository, run these commands.

```bash
git fetch origin
git switch feat/ai-configuration
git pull --ff-only
uv sync --locked
uv run --locked python -m easehr.check_config ai
```

If you have no AI settings, the last command lists the missing variable
names. This is expected. It has not contacted Google. Package installation
and Git may need the internet.

For the first test, pick a Gemini model that supports JSON responses and
is available to your project. Check your [model options](https://ai.google.dev/gemini-api/docs/models)
and [current price and quota](https://ai.google.dev/gemini-api/docs/pricing).
Replace `gemini-MODEL-ID` below with the full model ID, without a
`models/` prefix. The example is deliberately a placeholder.

**Bash**

```bash
export EASEHR_ENVIRONMENT=development
export EASEHR_AI_PROVIDER=gemini
export EASEHR_AI_MODEL=gemini-MODEL-ID
uv run --locked python -m easehr.check_config ai --prompt-key
```

**PowerShell**

```powershell
$env:EASEHR_ENVIRONMENT = 'development'
$env:EASEHR_AI_PROVIDER = 'gemini'
$env:EASEHR_AI_MODEL = 'gemini-MODEL-ID'
uv run --locked python -m easehr.check_config ai --prompt-key
```

When the private terminal asks for the key, paste it and press Enter.
Nothing should appear as you type. The checker refuses a prompt that
would show the key. Do this in a private terminal outside any shared
workspace, recording or screen share. A successful offline check only
means the values passed local checks. It cannot confirm that Google
accepts your key or that your project has quota.

## Try one real Gemini request

Use a separate, restricted test key. Keep it out of chat, screenshots,
commits, command arguments and the frontend. Review your provider's
billing settings first. A live call can use quota or incur charges.

In either shell, with the previous settings still in place, run this
only when you want to contact Google.

```bash
uv run --locked python -m easehr.check_config ai --live --prompt-key
```

Type the key again. The command sends one fixed test to Google's Gemini
API. It asks for the job title and work mode in the sentence “Green Farm
needs a remote Python developer.” The expected answer is **python
developer** and **remote**. No CV, company policy, employer record or
private file is included. The CLI reports success only if the model
returns those values as expected. It never displays the raw reply.

| Exit code | Meaning |
| --- | --- |
| 0 | The requested check passed |
| 1 | The live request failed or returned an unexpected answer |
| 2 | Check settings, options or terminal privacy. Live calls are disabled in testing |

If a live check fails, check model availability, credentials, network
access and quota. A very small output limit can cut off the answer.
Avoid repeated calls while investigating. If a secret escapes, revoke
it at the provider, replace it and review provider activity.

## Keep each service separate

The new settings read process variables. They do not automatically load
the project's shared `.env` or database role files. The commented lines
in [the example](../.env.example) list variable names. Existing local
database and Mailpit settings keep their own loading rules.

| Check | Required settings for that process |
| --- | --- |
| ai | `EASEHR_AI_PROVIDER=gemini`, `EASEHR_AI_MODEL`, `EASEHR_GEMINI_API_KEY` or the hidden prompt |
| r2 | `EASEHR_R2_ACCOUNT_ID`, `EASEHR_R2_ACCESS_KEY_ID`, `EASEHR_R2_SECRET_ACCESS_KEY`, `EASEHR_R2_BUCKET_NAME` |
| redis | `EASEHR_REDIS_URL`. Use an authenticated `rediss://` URL for remote connections and deployments |
| resend | `EASEHR_RESEND_API_KEY`, `EASEHR_EMAIL_FROM` |

With the matching variables supplied privately, run the checks separately.

```bash
uv run --locked python -m easehr.check_config r2
uv run --locked python -m easehr.check_config redis
uv run --locked python -m easehr.check_config resend
```

These three checks validate configuration only. They cannot upload a file,
send a message, start a worker or verify a connection. Never put secrets
in `NEXT_PUBLIC_*` variables. For staging, supply only the credentials
needed by each server process through the host's secret settings. Use
separate provider resources and keys for development, staging and
production. Set `EASEHR_ENVIRONMENT` explicitly and leave
`EASEHR_DEBUG=false`. Git and Docker ignore rules help prevent accidental
copies. They cannot hide a file from someone who has filesystem access.

## Follow the code

1. [Service settings](../src/easehr/core/integration_config.py) check each
   group separately. [Shared settings](../src/easehr/core/config.py)
   reject debug mode in staging and production.
2. [The command](../src/easehr/check_config.py) reports field names
   without printing values. Never log raw validation errors or settings.
3. [The Gemini check](../src/easehr/integrations/gemini.py) sends the
   credential in a header to a fixed HTTPS host. It skips redirects and
   automatic retries. It caps the reply at 64 KiB. Timeout defaults to
   30 seconds and the output limit to 1,024 tokens. The step setting
   defaults to 10 for future agent workflows. This probe makes one call.
4. [The tests](../tests/test_integration_config.py) use a fake network
   service, including a response that tries to echo a secret.

The existing LangGraph routing still uses local rules. This check does
not connect a language model to HR records. A future recruitment draft
must be scoped to the signed-in company and reviewed before publication.
