# Phase 5.10 — Share an employee document

Pat works in HR. Ada needs a copy of her training certificate. Pat
checks Ada's company and employee number, picks the certificate and
sets an expiry date. Ada can download it from her own record. Her
manager cannot open it, even with the document ID.

**Local practice only. Use made-up PDFs.** Never use a real contract,
identity document, medical file or payroll record in this build.

## Who can use it?

- A member can list and download files on their own active record.
- HR can list, upload, download and withdraw files for active ordinary
  employees in the same company. HR cannot upload to their own record.
- Being an owner, manager, administrator or security reviewer gives no
  extra document access.
- Everyone needs a sign-in less than five minutes old with one of two
  registered non-syncable keys. An authenticator code alone cannot open
  documents. Suspension closes access. Restoration makes unexpired,
  unwithdrawn files available again.

## Set up the practice run

Use the [employee setup](EASEHR_ENGINEERING_PROGRESS_16.md) and the
[passkey guide](EASEHR_ENGINEERING_PROGRESS_07.md). Run commands from the
repository root on a trusted Linux computer with Docker. Stop older
servers and back up the database and keys separately before upgrading.

1. Run `uv sync --locked`, start local PostgreSQL and Mailpit, then run
   `uv run alembic upgrade head`. Migration 0019 adds files and access
   records. A downgrade is blocked to avoid destroying them.
2. New MFA setup generates `EASEHR_DOCUMENT_KEY` in the ignored
   `.env.mfa` file. For an existing setup, add it once with the commands
   below. Keep the key private. Losing or replacing it can make every
   saved PDF unreadable. Do not reuse the MFA key.

```bash
if [[ -f .env.mfa && ! -L .env.mfa ]] && ! grep -qi '^EASEHR_DOCUMENT_KEY=' .env.mfa; then
    chmod 600 .env.mfa &&
    key=$(openssl rand -hex 32) &&
    printf '\nEASEHR_DOCUMENT_KEY=%s\n' "$key" >> .env.mfa
    unset key
fi
```

3. In a separate terminal run `bash scripts/scan_documents.sh`.
   Docker downloads the pinned ClamAV image on first use. The scanner
   itself runs without network access. Wait for it to become healthy
   in `docker ps`. Keep it running while testing. Stop it with Ctrl+C.
4. Start the local sign-in server in a second terminal.

```bash
uv run uvicorn easehr.modules.authentication.passkey_app:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

## Share a file

1. Sign in as HR. Open [Employee records](http://localhost:8765/workforce),
   choose the company, check the employee number and click **View documents**.
2. Pick **Letter**, **Certificate** or **Contract**. Choose a date from
   tomorrow through 365 days ahead. Access stops at the **start** of that
   date in UTC. For example, a file expiring on June 5 closes when June 4
   ends in UTC.
3. Choose a simple PDF up to 2 MiB. Click **Scan and upload** and check
   the person again. The employee can download it immediately. The limit
   is 20 active files per employee and 50 uploads per company per 24-hour
   window.
4. Sign in as the employee in a separate browser profile. Choose **View
   documents** and **Download**. Keep the saved copy private.
5. HR can choose **Withdraw**. This blocks future downloads. It cannot
   erase copies people already saved. Expiry and withdrawal keep the
   encrypted record in the database.

If a file is refused, check the sign-in time, keys, scanner health and
date. The app accepts a limited range of PDF 1.x files with a classic
index. It rejects many forms, links, encrypted PDFs, attachments and
edited files. A safe PDF can also be rejected. Never disable scanning.

## Security review

- The browser skips the original filename. The PDF can still contain
  author names and other metadata. EaseHR checks the file
  size, PDF structure and common active features. ClamAV scans the bytes
  before storage and again before download. Missing, late or unclear
  scan answers block the transfer. A clean scan cannot prove a PDF is safe.
- AES-256-GCM encrypts each file with a fresh random nonce. The company,
  member, document ID, category and expiry are checked with the file.
  Changing any of those values breaks the integrity check. IDs, category,
  dates and access events remain readable to the database operator.
- After scanning, EaseHR checks access again. If HR withdrew the file
  during the scan, the download stops. The database records the account,
  company, member, document ID, time, action and decision for authenticated
  requests that reach the document function. A successful download event
  means release was authorised. It cannot prove someone saved the file.
- Production needs centrally managed keys and rotation, automatic signature
  updates with freshness checks, isolated PDF sanitisation, protected audit
  copies and a retention and deletion policy. The local scanner uses the
  signatures bundled in its image. A compromised app can access the key.
  A trusted HR officer could still choose the wrong recipient.

## Repeat the tests

Run `bash scripts/db_roles.sh test` for isolated database, browser and
scanner protocol checks. The regular suite simulates scanner decisions.
With the scanner running, use
`EASEHR_TEST_CLAMD=1 bash scripts/db_roles.sh test` to scan sample PDFs
with ClamAV. Some tests deliberately simulate a blocked scan or a change
of permissions during scanning. The browser test checks the downloaded
bytes, the generated name and withdrawal on a phone-sized screen.
