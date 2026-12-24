# Phase 6.12B.1 — Private employee PDFs in Cloudflare R2

Ada needs a letter from HR. HR chooses Ada and shares a made-up PDF.
EaseHR checks the file, scans it and encrypts it. For an enabled company,
R2 holds the encrypted bytes. PostgreSQL keeps the permission record and
a short fingerprint of the encrypted file. Ada signs in to EaseHR to get
her letter. She never needs a bucket password or a public file link.

**Local practice only.** This covers letters, contracts and certificates
up to 2 MiB. Images, CVs and policy search need separate rules. Use only
fictional files. The server does not check Cloudflare's public access
settings. Keep the test bucket private.

## Run without a Cloudflare account

Back up your practice database and keep the original document encryption
key safe. Save local work and stop the old server. In Bash, run these
commands from the repository.

```bash
git fetch origin
git switch feat/private-r2
git pull --ff-only
uv sync --locked
uv run --locked pytest -q tests/test_r2.py
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
(cd web && npm ci --ignore-scripts && npm run build)
```

Look for `0038_r2_document_limits`. The tests simulate Cloudflare.
With the company list empty, [local document sharing](EASEHR_ENGINEERING_PROGRESS_27.md)
continues to use encrypted PostgreSQL storage. No old files move.

## Optional live practice on your own computer

1. In Cloudflare, create a separate R2 test bucket in the default
   jurisdiction. Keep the r2.dev address disabled. Do not attach a public
   domain, Worker or public access rule. Review storage and request costs.
2. Create an [R2 token](https://developers.cloudflare.com/r2/api/tokens/)
   with **Object Read & Write** limited to that one bucket. Save the S3
   access key ID and secret privately. Keep them out of Git, chat, the
   browser app, screenshots and shared terminals.
3. In the [company dashboard](EASEHR_ENGINEERING_PROGRESS_24.md), expand
   **Company ID** for a practice company. Stop the account server.
   Replace the placeholders below. Keep the square brackets and double
   quotes around the ID. Use a private Bash terminal with tracing off.

```bash
set +x
export EASEHR_ENVIRONMENT=development
export EASEHR_R2_ACCOUNT_ID='replace-with-account-id'
export EASEHR_R2_BUCKET_NAME='replace-with-bucket-name'
export EASEHR_R2_DOCUMENT_COMPANIES='["replace-with-company-uuid"]'
read -rsp 'Access key ID (hidden) ' EASEHR_R2_ACCESS_KEY_ID
echo
read -rsp 'Secret key (hidden) ' EASEHR_R2_SECRET_ACCESS_KEY
echo
export EASEHR_R2_ACCESS_KEY_ID EASEHR_R2_SECRET_ACCESS_KEY
uv run --locked python -m easehr.check_config r2
```

The check validates settings locally. It cannot confirm the bucket exists
or that Cloudflare accepts your token. Keep the original document key
configured in the account service. In a separate terminal start
`bash scripts/scan_documents.sh` and wait for a healthy scanner. In the
terminal with the R2 settings, start the server.

```bash
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

4. Sign in with a recent HR passkey. Open **Private documents**, select
   a fictional employee and share a test PDF. Check the Cloudflare
   dashboard for an object under `employee-pdf/v1/`. In another browser
   profile, sign in as that worker and download the PDF. Withdraw the
   letter as HR. A new download should now fail.
5. Stop the server. Run
   `unset EASEHR_R2_ACCESS_KEY_ID EASEHR_R2_SECRET_ACCESS_KEY EASEHR_R2_DOCUMENT_COMPANIES`.
   Revoke the test token when finished. Removing a company from the list
   blocks its R2 downloads and sends future uploads to PostgreSQL.
   Restoring access requires the same bucket, company ID, document key,
   database records and valid credentials.

## What can go wrong?

- The [document service](../src/easehr/modules/organisations/documents.py)
  checks access before and after storage work. A failed R2 upload
  cannot silently become a local upload. A company gets 50 R2 upload
  attempts per day, including failed transfers. This is no billing cap.
- The [R2 client](../src/easehr/integrations/r2.py) signs requests with
  Botocore and uses separate company paths in one bucket. A shared token
  can reach all encrypted objects in that bucket. Protect the server.
  The application checks permissions and binds encryption to the company,
  worker, document, category and expiry.
- A changed file, missing key or unavailable scanner blocks release.
  Expiry and withdrawal block access but leave the encrypted object in
  storage. Existing downloaded copies remain with their recipients.
- If access changes during upload, EaseHR attempts to remove the newly
  written object after a definite rejection. A lost response, crash or
  failed cleanup can leave an unreferenced object. Reconcile storage
  against database records before deleting anything. See the [orphan review guide](EASEHR_ENGINEERING_PROGRESS_47.md). Record retention
  rules remain open before real employee use.
