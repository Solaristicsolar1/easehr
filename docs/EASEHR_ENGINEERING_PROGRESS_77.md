# Try the recruitment agent with Groq on WSL

Start with one fictional job. The first check calls a real model without reading
the company database. The second uses the signed-in app. Keep your key private.
Never send a real CV, employee record, password or contact detail in a brief.

## 1. Watch a draft travel through LangGraph

Create a key at [Groq Console](https://console.groq.com/keys).
Save it once in a private env file beside the main .env in the project root.
Git and Docker ignore this file. Keep it out of screenshots.

```bash
cd ~/projects/easehr
uv sync --locked
touch .env.ai
chmod 600 .env.ai
nano .env.ai
```

Enter these two lines, replacing YOUR_KEY with the actual key without quotes.

```dotenv
EASEHR_GROQ_API_KEY=YOUR_KEY
EASEHR_AI_MODEL=openai/gpt-oss-20b
```

Press Ctrl+O, Enter, then Ctrl+X. Run the first command to check the file.
The second sends a fictional job to Groq and may use provider quota.
Do not export another Groq key in this terminal.

```bash
uv run --locked python -m easehr.check_config ai --groq
uv run --locked python -m easehr.check_config ai --groq --live
```

A pass ends with **Groq draft received → validated → ready for HR review**.
That means one model call produced the right shape of answer. It does not
prove every fact is correct or test your HR account. Nothing is stored by
EaseHR. A failed check reports the stage without printing the key or response body.
It makes no automatic retries. Keep .env.ai private.

| Message | Next step |
| --- | --- |
| HTTP 401 | Check that the key is active in Groq Console. |
| HTTP 403 or 404 | Check project access to the displayed model. |
| HTTP 429 | Check usage limits and wait before trying again. |
| Connection failed or timed out | Check WSL connectivity to api.groq.com. Keep TLS verification on. |
| EaseHR rejected the draft | Groq replied. The listed fields failed local validation. Keep the key and report the field names. |

### If the model returns HTTP 404

Keep the key. Ask [Groq for its model list](https://console.groq.com/docs/models).
This sends no job and displays only models supported by EaseHR.

```bash
uv run --locked python -m easehr.check_config ai --groq --list-models
```

Pick one printed name. For example, if the smaller Llama model appears, run
the following in the same WSL terminal you will use for the server.

```bash
export EASEHR_AI_MODEL=llama-3.1-8b-instant
uv run --locked python -m easehr.check_config ai --groq --live
```

The list shows catalog entries. Only a live draft confirms permission to
generate. Each live check makes one attempt. The launcher uses the same
exported name until you close this shell or run `unset EASEHR_AI_MODEL`.
To keep a working model across restarts, set EASEHR_AI_MODEL once in .env.ai.
An exported model takes precedence. Run `unset EASEHR_AI_MODEL` to use the saved choice.
The offline check prints the selected model. Older key-only files still default to llama-3.3-70b-versatile. If every listed choice returns 404, check
Groq project permissions. If the list itself returns 404, check access to
api.groq.com from WSL before trying another model.

## 2. Use the signed-in application

Stop practice mode first. Keep your existing database, role files and intake key.
Follow [the WSL guide](WSL_LIVE_RECRUITMENT.md) through step 3 for account
setup, backups and migrations. Check that the owner and HR accounts are
active. Find **Company ID** on the dashboard. Stop the normal launcher
with Ctrl+C. Run the following, replacing YOUR-COMPANY-ID with that UUID.

```bash
(cd web && npm ci --ignore-scripts && npm run build)
docker compose up -d --wait postgres mailpit
uv run --locked alembic current --check-heads
bash scripts/start_recruitment.sh --groq YOUR-COMPANY-ID
```

The accounts server reads .env.ai automatically. The key stays in that file
after shutdown. Keep it private and rotate it if exposed.
The launcher enables local recruitment monitoring and Groq drafts for one
company. Practice mode stays offline. This option does not enable Groq for
policy answers, CVs or hiring decisions.

1. Open [accounts](http://localhost:8765/) and sign in as HR using a passkey.
   Open the company and find **Draft a vacancy**. Sign in again if the
   five-minute proof has expired. The owner cannot draft as HR.
2. Select **Groq**, choose **Use example**, read the brief and tick the box.
   Click **Generate draft** once. Switching provider clears the checkbox.
   The server rejects a provider that differs from its configuration.
3. Compare the draft with your brief. Did it add a salary, qualification or
   location you never requested? Fix errors with **Edit generated draft**.
   Add the missing fields and submit for a separate owner's approval.
4. Continue [from publication to interview](WSL_LIVE_RECRUITMENT.md#4-book-an-interview).
   After a candidate applies, refresh the Agent Activity Centre after about
   30 seconds. Look for the task to read the application. This local routing
   step does not call Groq. Check messages in [Mailpit](http://127.0.0.1:8025/).
5. Stop with Ctrl+C. Restart without --groq to run without this key.
   The signed-in app keeps its database records. Never share keys, codes or
   private job information when reporting a problem.

## Read the full implementation in order

| File | What to look for |
| --- | --- |
| [HR screen](../web/src/vacancy-draft.tsx) | The checkbox records which provider HR agreed to use. |
| [Vacancy endpoint](../src/easehr/modules/organisations/vacancy_drafts.py) | preview checks the account and company before and after the call. Draft defines the five allowed fields. |
| [Database gate](../src/easehr/database/migrations/versions/0037_vacancy_drafts.py) | Limits requests and checks that the HR passkey sign-in is fresh. |
| [Tools](../src/easehr/modules/organisations/agent_tools.py) | One run can ask for one draft. It cannot publish or hire. |
| [LangGraph](../src/easehr/modules/organisations/recruitment_graph.py) | Follow draft → validate → review. A bad answer ends the run. Only status labels move between steps. |
| [LangChain and Groq](../src/easehr/integrations/groq.py) | ChatPromptTemplate separates instructions from the fictional brief. The server requests JSON and rejects unexpected replies. |
| [HTTP client](../src/easehr/integrations/_model_http.py) | Enforces timeout, response size and no redirects. |
| [Recruitment monitor](../src/easehr/modules/organisations/recruitment_monitor.py) | Checks for work while the application is running. |
| [Supervisor](../src/easehr/modules/organisations/supervisor.py) | Routes tasks by rules. An overdue reply takes priority over an unread application. |
| [Model tests](../tests/test_groq.py) | Simulates the provider so CI needs no paid service or secret. |

To see the graph succeed and fail without using a key, run
`uv run --locked pytest -v tests/test_recruitment_graph.py tests/test_groq.py`
from the project root. These tests need no database or live key.
