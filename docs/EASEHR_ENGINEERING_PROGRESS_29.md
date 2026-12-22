# Phase 6.9 — A private report and its LangGraph supervisor

Ada has a concern about HR. She chooses an independent security reviewer
instead. She confirms the person is safe to contact and writes a fictional
report. EaseHR saves the encrypted text and the waiting state together.
Ada gets a reference she can use to check progress in her account.

## What the supervisor knows

The [LangGraph code](../src/easehr/modules/organisations/supervisor.py)
takes two yes-or-no answers. Is the chosen reviewer still eligible? Did Ada
mark her report urgent? It never receives the message, names, company or ID.

| Situation | What happens |
| --- | --- |
| Reviewer unavailable when routing runs | Hold the report and show Ada that she needs another safe channel |
| Eligible reviewer and urgent report | Put it first in that person’s inbox |
| Eligible reviewer and routine report | Place it in the normal review queue |

The worker locks one waiting record while it runs the graph. PostgreSQL
checks the destination again. A crash before commit leaves the report waiting.
Two workers cannot route the same report twice. A suspended or reassigned
reviewer loses access. EaseHR never sends a held report to a substitute.

The graph uses fixed rules. This demo has no language model, automatic
conflict detection, live on-call service or emergency dispatch. Ada must
choose someone independent. If nobody is safe to choose, use a different
trusted channel. For immediate danger, contact local emergency services.

## Try it on your computer

Use fictional accounts and a test database. Follow the [account setup](EASEHR_ENGINEERING_PROGRESS_23.md)
and [company setup](EASEHR_ENGINEERING_PROGRESS_24.md). Back up the database
and keys. Stop the account server and old deadline worker before upgrading.
From the project root run the following in Bash.

```bash
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
```

New MFA setups generate a separate case key. For an existing setup, run
this once if you have never stored reports. Keep the original key if you
have used this feature before. Losing it makes saved messages unreadable.

```bash
if [[ -f .env.mfa && ! -L .env.mfa ]] && ! grep -qi '^EASEHR_CASE_KEY=' .env.mfa; then
    chmod 600 .env.mfa &&
    key=$(openssl rand -hex 32) &&
    printf '\nEASEHR_CASE_KEY=%s\n' "$key" >> .env.mfa
    unset key
fi
```

Start the account server in one terminal.

```bash
uv run uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Start the local worker in another terminal. It now checks both leave
deadlines and confidential reports. An idle worker checks every 30 seconds.

```bash
uv run python -m easehr.modules.organisations.deadlines
```

1. Sign in at [EaseHR](http://localhost:8765/) and choose the company.
   Use **Report or check status**. Select a named recipient and submit.
2. Use a separate browser profile for the chosen HR officer or designated
   security reviewer. Sign in with one of two registered non-syncable keys.
   Open **Reviewer inbox**, read the report and acknowledge receipt.
3. As Ada, open **Report or check status** again. Acknowledgement means
   a human confirmed receipt. The waiting inbox removes the entry. Human
   follow-up and investigation happen outside this first demo.

## Security and limits

Reports are linked to an account. Anonymous reporting, independent review of
held cases, reminders for overdue acknowledgements, investigation records and
retention controls are future work. The receipt is a reference. Knowing it
alone gives no access. Both roles need a sign-in within the past five minutes.
The reviewer can see the text only before acknowledgement. The dashboard
shows up to 50 recent receipts and 50 waiting cases. Check receipts after
a lost connection before submitting again.

The app encrypts text with a dedicated key and binds it to the company,
case and selected membership. The local server can decrypt it. Protect the
host, backups and keys. Raw table access is blocked for application roles.
Tests exercise a different company, other reviewers, a manager, the owner,
self-selection, concurrent routing, suspension and the mobile browser flow.
