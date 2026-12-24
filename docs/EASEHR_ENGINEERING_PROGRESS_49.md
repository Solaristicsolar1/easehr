# Phase 6.12C.1 — Review a company policy

Imagine Green Farm's handbook says workers get 15 days off. HR proposes
20 days. Until the Root Owner approves the change, employees still read
15 days. Returning the proposal leaves the old rule in place. Approving
it replaces the old version in the library.

**The library records the words of a policy.** It does not change leave
balances, payroll or attendance settings. Use fictional text in this
local practice app. No policy goes to Gemini, a vector index or R2.

## Run locally

Stop the server, save local changes and back up your database. Keep the
original document encryption key. Losing it can make your policies and
employee documents unreadable. From the repository in Bash run these
commands.

```bash
git fetch origin
git switch feat/policy-review
git pull --ff-only
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
uv run --locked alembic current
(cd web && npm ci --ignore-scripts && npm run build)
uv run --locked uvicorn scripts.serve_accounts:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Look for `0041_policy_versions`. Use the [account](EASEHR_ENGINEERING_PROGRESS_23.md)
and [company](EASEHR_ENGINEERING_PROGRESS_24.md) guides to set up three
fictional people in separate browser profiles. Use the existing
`EASEHR_DOCUMENT_KEY` in the local MFA service. No new API key is needed.
Use a recent passkey sign-in with both device-bound keys registered.
Sign in again if more than five minutes pass.

## Try it with three accounts

1. **Root Owner** — Open [Companies](http://localhost:8765/companies).
   Choose Green Farm, then **Review file permissions**. Enable **Company
   policies** and save. Leave search off for this exercise.
2. **HR** — In the same company, choose **Open policy library** and
   **New policy**. Enter “Annual leave” and “Employees receive 15 days
   of annual leave.” Choose **Submit for review**.
3. **Employee** — Open the library. The pending policy should be absent.
4. **Root Owner** — Open the library, choose **View versions** and read
   the wording. Choose **Approve for everyone** and confirm the exact version.
5. **Employee** — Choose **Refresh policies**. Check the title, version
   number and words. A copy already open in a browser can be out of date.
6. **HR** — Refresh, choose **View versions**, then **Draft next version**.
   Change 15 to 20 and submit. A draft lives in the form until you submit.
   Closing the form, losing access or a failed save can lose unsent edits.
7. **Root Owner** — Refresh, open the versions and choose **Return to HR**.
   The employee should still see 15 days. HR can use the returned wording
   to prepare version 3. Approve that version and check that only 20 days
   appears after the employee refreshes.
8. **Root Owner** — To remove the current rule, choose **Withdraw policy**
   on the current version and confirm. Employees lose access on the next
   read. EaseHR does not silently restore an older rule.

## How the safeguards work

- The [server](../src/easehr/modules/organisations/policies.py) encrypts
  the title and text together. It derives a company-specific key from
  the document key. Copying encrypted bytes to a different company,
  policy or version causes the integrity check to fail.
- The [database](../src/easehr/database/migrations/versions/0041_policy_versions.py)
  checks the live session, company, role and settings. It records author,
  reviewer, withdrawal and timestamps. HR and the Root Owner can inspect
  the version history. The author cannot approve their own submission.
- Only one submission can await review per policy. Decisions name the
  policy, version and unique file ID. Two conflicting decisions cannot both
  win. If a stored version cannot be decrypted, the decision rolls back.
- Only an approved version receives a company-wide access record.
  Replacement or withdrawal revokes the old record immediately. Turning
  policies off hides the library without deleting history. Turning it
  back on restores access to current policies.
- This first release supports 30 company-wide text policies per company,
  50 versions each, 120 characters per title and 4,000 per body.
  Restricted HR-only content, file imports, reviewer comments, future
  effective dates and automatic expiry are outside this release.

## Check it yourself

After building the web app, run the [policy tests](../tests/test_policy_library.py)
and mobile browser flow against disposable services.

```bash
EASEHR_TEST_WEB=1 PYTEST_ADDOPTS='-k "policy_library or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```

Next, search should return only current, readable policy passages and
cite the exact version. The search switch alone does not enable a model.
