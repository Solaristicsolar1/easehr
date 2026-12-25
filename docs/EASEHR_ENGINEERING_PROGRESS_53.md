# 6.12C.1E — A reminder and a receipt

Imagine Ada takes a week off. While she is away, HR publishes a new gate
rule. EaseHR pauses her reminder. When she comes back and opens her company,
she sees how many current policies still need her attention. If the gate
rule ended while she was away, she won't be asked to read it.

## Try this on your computer

Use the [WSL setup guide](WSL_LOCAL_TESTING.md) and fictional accounts.
Sign in with a fresh passkey for each person.

1. As HR, submit a policy called **Garden gate**. Leave its audience and
   dates blank. Have the owner approve it using your company's
   [review route](EASEHR_ENGINEERING_PROGRESS_52.md).
2. Sign in as an employee and open the company. Look for **1 policy needs
   your acknowledgement** if this is the only current policy.
3. Choose **Open policy library**. Read the rule. Select **Acknowledge
   version 1**, then **Later**. The reminder stays. Opening a page never
   signs anything for you.
4. Repeat that step and choose **Confirm acknowledgement**. A timestamp
   appears. The receipt records that you said you read this version. It
   cannot prove understanding or agreement.
5. As HR, choose **View acknowledgements** on the current policy. If a new
   draft is waiting, open **View versions** to find the current one.
   You can see who is waiting, whose reminder is paused and who confirmed.
   The report shows up to 50 people per page. Refresh to see changes.
6. Approve a second version. The employee gets a new reminder. The old
   receipt stays in the database and only covers version 1.

## How the rules work

- The reminder is an in-app count. It updates when the employee opens the
  company or refreshes the library. There is no background email, SMS or
  push delivery. There is no charge for a messaging service.
- Full-day leave uses the approved dates, including the final day in UTC.
  Partial leave uses its exact start and finish. Reading stays available
  during leave. The screen pauses the prompt until the next check after
  leave ends. The report leaves out the reason for absence.
- This release covers every eligible current policy for accounts with the
  employee role. That includes contractors who use that role. Managers and
  reviewers have separate duties. The HR report reflects today's eligible
  employees, so it is unsuitable for a historical compliance audit.
- If a policy is withdrawn, replaced, expired or no longer applies, a
  previously opened tab cannot confirm it. Refresh to get the current list.
  Repeating a successful request keeps the first timestamp.

## For developers

The [database](../src/easehr/database/migrations/versions/0045_policy_receipts.py)
reuses the approved library and its company checks. It gets the employee
from the session. Each file ID identifies one immutable policy version.
The [API](../src/easehr/modules/organisations/policies.py) verifies the
encrypted text inside the same transaction as the receipt. A failed check
rolls the write back. The reminder endpoint only returns a count.

After building the web app, run the database and mobile checks.

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "policy_library or eligibility or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```
