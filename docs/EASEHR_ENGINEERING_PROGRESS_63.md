# Phase 6.12E.4 — Check the email before accepting an application

Imagine someone knows Ada's email address. They can ask for a code, but
they need the code from Ada's inbox to finish. Asking for a code does
not take Ada's place. The first completed application for that address
and job wins.

**Practice only.** Mailpit is a shared test inbox. Anyone who can open
it can read every code. Use fictional data and keep it on your machine.
This exercise checks the flow. A real pilot needs private email delivery.

## Try it in WSL

1. Follow [local setup](WSL_LOCAL_TESTING.md) on `feat/candidate-verification`
   through migration `0054_candidate_verification`. Start Mailpit with the
   local stack. Use the [candidate setup](EASEHR_ENGINEERING_PROGRESS_62.md)
   for the shared application key, two servers and a newly published job.
   Use the steps below for the application itself.
2. Open the job, type `ada@example.com` and click **Send application code**.
   The form opens even if the rate limit has stopped another message.
3. Open [Mailpit](http://127.0.0.1:8025/). Find **EaseHR application code**
   for Ada. Copy the 24 characters into **Application code** on the job
   page. Keep the email and job the same. The code lasts 15 minutes.
4. Add a fictional name, note and any required PDF. Check consent and
   submit. The assigned HR author can now open **Review applications**.
   The code is never included in the review.
5. Try reusing that code or changing one character. No second record should
   appear. A new code for the same address and job still keeps the first
   application. Up to three emails per address and job are allowed in
   15 minutes. There is also a 30-message limit per job per minute.
   An email outage can use a request slot. Wait before trying again.

## What gets erased

HR access ends after 90 days. To also **permanently delete** expired
practice applications, set this in the careers terminal before starting
the server. Leave it unset to keep scheduled deletion off.

```bash
export EASEHR_CANDIDATE_CLEANUP=true
```

The careers server runs cleanup at startup and hourly while it is running.
Each pass removes up to 100 expired applications, their CV permissions
and local CVs. It also clears up to 500 expired codes. Expired codes
cannot be used even when cleanup is off. New code requests also clear
old codes. Stopping the server stops scheduled cleanup.

For R2, each pass checks up to 25 queued objects. Keep the same private
bucket and company settings. EaseHR records the expected encrypted file
digest before uploading. If the upload finishes but saving the application
fails, cleanup can check for the leftover object after an hour. It checks
the digest and uses the object's version tag to avoid deleting a changed
file. Failed checks stay queued for retry. Backups, Mailpit, downloaded
copies and old bucket versions have separate lifetimes.

## Code map and limits

- [Careers server](../scripts/serve_careers.py) handles the two form steps.
- [Application service](../src/easehr/modules/organisations/applications.py)
  builds a keyed fingerprint from the job, email and random code. The
  database stores the fingerprint. Codes stay out of URLs and saved CVs.
- [Database migration](../src/easehr/database/migrations/versions/0054_candidate_verification.py)
  consumes the code and saves the application in one transaction. If a
  storage error rolls the transaction back, the code remains usable
  until it expires.
- Earlier applications remain on file and have no new proof of email
  ownership. Use new listings for tests. Before a pilot, review those
  records, agree on company retention rules, monitor deletion retries
  and verify real storage and mail delivery. Email access alone does
  not establish someone's legal identity.
