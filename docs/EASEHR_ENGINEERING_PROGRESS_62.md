# Phase 6.12E.3 — Apply for a job and review it privately

> For current submissions use [email verification](EASEHR_ENGINEERING_PROGRESS_63.md). It replaces step 6 and the earlier email and retention limits below.

Use made-up people and files only. A visitor can read a job and apply.
Only the HR member who wrote that vacancy can open its inbox. Even the
owner who published the job cannot read it through the inbox.

## Try it without a CV first

1. Follow the [WSL setup](WSL_LOCAL_TESTING.md) through migration
   `0053_candidate_intake` and the web build. Stop any running accounts
   and careers servers with Ctrl+C.
2. Create a private key once in WSL. This command refuses to overwrite a
   saved key. Keep it outside Git. Losing it locks you out of saved applications.

   ```bash
   umask 077
   mkdir -p "$HOME/.config/easehr"
   (set -C; openssl rand -hex 32 > "$HOME/.config/easehr/intake.key")
   ```

3. Open two WSL terminals in the repository. Run this line in **both**.
   Keep the other settings from the WSL guide. Never paste the key into chat.

   ```bash
   export EASEHR_APPLICATION_KEY="$(cat "$HOME/.config/easehr/intake.key")"
   ```

4. Start accounts in the first terminal.

   ```bash
   uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
   ```

   Start careers in the second.

   ```bash
   uv run --locked uvicorn scripts.serve_careers:app --host 127.0.0.1 --port 8001 --no-proxy-headers --no-access-log
   ```

5. At http://localhost:8765 follow [vacancy review](EASEHR_ENGINEERING_PROGRESS_60.md).
   Have HR submit a new job and the Root Owner approve it privately.
   Choose **Publish to careers**, enter the country and select **Accept
   applications without CVs**. Make the candidate note required. Confirm
   publication. Leaving applications closed keeps the job read-only.
6. Open **View job** in a private browser window. Try Ada Demo,
   `ada@example.com`, a short note and the consent box. Submit twice.
   Both attempts should show the same receipt. Nobody gets an email yet.
7. Sign back in with the author's passkey. In **Vacancy reviews** open
   **Review versions** and **Review applications**. Expect one Ada.
   Choose **Hide applications** before sharing your screen. Withdraw approval
   as the owner and try the old job link. It should stop accepting applications.

## Try a CV

Run `bash scripts/scan_documents.sh` in another terminal and wait for
ClamAV to be ready. Enable candidate CVs in company file permissions.
Publish a new role with **Require a CV**. Try a small fictional PDF
(up to 2 MiB). Use **Download CV** as the author. EaseHr checks the PDF
on entry and again before download. It checks access again after scanning.
Turning CV permission off blocks downloads. Jobs requiring a CV pause intake.
Jobs with optional CVs keep accepting applications without uploads.
A scanner can miss threats. Keep PDF readers updated.

Encrypted CVs stay in PostgreSQL by default. To practice with R2, set
the six CV and application variables shown in [the example](../.env.example)
in both server environments before startup. Use a separate private bucket,
bucket-scoped credentials and a JSON list of internal company UUIDs in
`EASEHR_CV_R2_DOCUMENT_COMPANIES`. Only listed companies use R2.
Keep the bucket private and never expose keys to the browser.

## Security limits before a real pilot

- The [intake code](../src/easehr/modules/organisations/applications.py)
  encrypts details and files separately. The [database rules](../src/easehr/database/migrations/versions/0053_candidate_intake.py)
  check the live listing, company and reviewer. A listing allows 30 attempts
  per minute. Someone could use up that allowance.
- The first submission for an email wins. Someone could submit another
  person's address first. Verify email ownership before real recruiting.
- Reviewer access lasts up to 90 days. Records and files still exist after
  that. Add scheduled deletion and reconcile uploads left behind if R2
  saves a file but the database transaction fails.
- Tests simulate R2 and scanner responses. Test the actual private bucket
  and scanner with fictional files before inviting a tester. No AI reads or
  ranks these applications.
