# Phase 6.7 — Documents and leave in the company dashboard

Ada needs a letter from HR and two days off next month. She can now do both
from the same local account. Her manager can decide on the dates. Managing
Ada gives the manager no access to her letter or her leave category.

## Try it locally

1. Follow the [account setup](EASEHR_ENGINEERING_PROGRESS_23.md) and
   [company setup](EASEHR_ENGINEERING_PROGRESS_24.md). Use fictional people.
   Rebuild the website with `(cd web && npm run build)` and restart the
   account server on localhost:8765. This phase uses the existing database
   tables. Keep the original MFA and document keys.
2. Sign in as the Root Owner. Choose the company, a calendar year, then
   **Edit leave policy**. Set working days, holidays and allowances. An HR
   officer must have assigned the employee a manager before they can apply.
3. Sign in as the employee in a separate browser profile. In the company
   overview choose **Request or withdraw leave**. Enter the first and last
   dates, check the working-day count and submit. Pending days are reserved.
4. In the manager’s company overview choose **Review team requests**. Check
   the company, worker and dates before approving or rejecting. The employee
   can withdraw a pending request. The owner handles calendar settings.
5. To try file sharing, start `bash scripts/scan_documents.sh` in another
   terminal and wait for the local scanner to become healthy. Sign in as HR,
   choose a worker under **Private documents**, then **View worker documents**.
   Choose a type, an expiry date and a fictional PDF up to 2 MiB. Confirm the
   recipient before sharing.
6. As the worker, choose **View my documents** and **Download**. HR can
   withdraw the file. Withdrawal stops new downloads. Anyone who already
   saved a copy still has that copy.

## What protects these actions?

The company and year follow the user into the leave screen. The server checks
the session, current role and company for every action. Document reads and
writes need a recent passkey sign-in from a registered non-syncable pair.
Files stay in the existing encrypted local store. The server checks access
again after scanning, including whether the browser session still matches
the one that opened the page. If the scanner is unavailable, uploads and
downloads stop. A clean scan reduces risk and cannot guarantee a safe file.

The browser tests follow a manager approving leave and HR sharing and
withdrawing a PDF that a worker downloads. They check that changing accounts
in the same browser blocks stale document requests. The routine test suite
uses a known fictional PDF and a scanner test double. The local scanner is
required to try real file transfers manually.

Next, save a background event together with the HR action that caused it.
That gives a future worker a reliable record of work still to do.
