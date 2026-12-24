# Phase 6.12B.2 — Find unfinished PDF uploads

Imagine Ada's letter reaches storage just as the server loses power.
The encrypted copy might exist even though the upload never finished.
We call that copy an orphan. We need evidence before we can remove it.

EaseHR now writes a receipt in PostgreSQL **before** a new R2 transfer.
It records the company, document ID, storage destination fingerprint,
encrypted file fingerprint, time and status. It leaves the PDF and its
original filename out of the receipt.

| What happened? | What happens next? |
| --- | --- |
| The document was saved | Its receipt becomes linked in the same database transaction. Cleanup skips it permanently. |
| HR withdrew a letter or it expired | Downloads stop. The stored document stays protected from orphan cleanup. |
| R2 confirmed the write but the final access check failed | EaseHR tries to remove that rejected transfer immediately after checking the encrypted copy and its version. |
| A transfer stopped without a clear answer | The receipt stays pending. A local operator can investigate it after the waiting period. |
| A file predates these receipts | The tool leaves it alone. It never searches for arbitrary bucket files. |

## Install and test without cloud keys

Stop the local server and back up the database. Save local work before
switching branches. Use Bash in the project folder.

```bash
git fetch origin
git switch feat/r2-retention
git pull --ff-only
uv sync --locked
uv run --locked pytest -q tests/test_r2.py
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
```

Look for `0039_document_receipts`. Update the server and database together.
The old server cannot register new R2 uploads after this migration.
Existing R2 files and encrypted PostgreSQL files remain readable with
the same keys and permissions.

## Preview in a local practice company

Use the [private R2 setup](EASEHR_ENGINEERING_PROGRESS_46.md) on this
branch. Keep the local MFA service configuration and R2 settings private.
Use fictional files only. This is an operator command, with no web or AI
tool for deletion. There is no scheduled job.

Cleanup starts disabled. Each participating company must be on the R2
list and have its own waiting period from 7 to 3,650 whole days.
The seven-day minimum is a safeguard for abandoned test uploads.
Choose a period that fits the company's recovery needs. The example
below uses 30 days.

```bash
export EASEHR_R2_ORPHAN_DAYS='{"replace-with-company-uuid":30}'
uv run --locked python -m easehr.document_cleanup --company replace-with-company-uuid
```

The preview reads PostgreSQL and makes no bucket request. It shows up
to 100 eligible IDs and start times. A receipt cannot tell us if a file
actually reached R2. An empty list is normal. Remove the company from
the setting to pause further operator cleanup.

## Before removing one test object

Use a dedicated private test bucket with no other writers. Confirm your
provider enforces conditional DELETE with If-Match using disposable data
before enabling removal. The simulated tests cannot prove this. Keep
the tool in preview mode if you cannot verify it. Never use an old
database backup to make cleanup decisions against a current bucket.

Review the company, ID, recovery needs and any hold on the data.
Only after approving removal of that exact test upload, run the preview
command again with `--remove` followed by that single document UUID.
This can permanently delete the encrypted object. There is no bulk option.

1. PostgreSQL rechecks the company, bucket, age and absence of a saved
   document. Claiming the receipt blocks late registration and a second
   cleanup attempt during the next five minutes.
2. EaseHR fetches the encrypted bytes without decrypting them. The
   fingerprint must match. The delete request includes the exact version
   tag returned by storage. There is no unconditional retry.
3. **removed** records a successful delete response. **missing** needs
   an explicit missing-key response. **held** means investigate before
   trying again. A changed file, ambiguous response or storage failure
   can cause this. A lost response may mean the deletion already happened.
   **disabled** means the configuration does not allow this operation.

A failed check keeps a claimed receipt separate from employee documents.
It can return to the preview after five minutes. An ordinary 404 without
a clear missing-key code stays unresolved. Receipts remain for review.

## What still needs a company decision?

Employee records need a separate retention policy covering legal holds,
required retention dates, approval, backups and evidence of destruction.
Do not apply this orphan waiting period to records. Define independent
permissions for CVs, employee photos and company policies before adding
those file types.

Read the [database rules](../src/easehr/database/migrations/versions/0039_document_receipts.py),
[operator command](../src/easehr/document_cleanup.py) and
[storage tests](../tests/test_r2.py).
