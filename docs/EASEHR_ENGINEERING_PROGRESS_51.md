# 6.12C.1C — Who can read a policy?

Imagine Ada works from home in Lagos. Her company has a rule for remote
workers in Nigeria. Ada needs both details on her record to see it. If she
switches to hybrid work, HR updates her record. On her next visit the rule
disappears. A page she already opened can still show the old text.

## Try it with fictional accounts

Use the [WSL guide](WSL_LOCAL_TESTING.md) to start EaseHR. Use a fresh
passkey sign-in for each account. The owner must enable company policies.

1. As HR, open **Policy library** and **Employee policy details**. Choose
   Ada, enter `NG` as her country, choose `remote` and save.
2. Choose **New policy**. Give it a title and a short rule. Enter topic
   `HOME_OFFICE`, country `NG` and work arrangement `remote`. Submit it.
3. As Root Owner, open **View versions**. Check the audience and dates
   before approving. HR and the owner can see the full history for review.
4. Sign in as Ada. Check that the policy appears. Try a second employee
   with no work details. They should see no trace of this policy.
5. As HR, change Ada to hybrid. Refresh Ada's library and check again.
6. Submit a separate rule with the same topic, country and dates but
   leave work arrangement blank. The owner should see an overlap warning.
   Return it to HR. A rule for Ghana (`GH`) can run alongside the first.

## Where each answer comes from

| Rule | What EaseHR checks |
| --- | --- |
| Country and jurisdiction | HR saves a two-letter code and optionally a company code like NG-LA. Use consistent codes. EaseHR checks the format only. |
| Work site | HR chooses an active site by its exact code. If the site changes, HR must confirm it again. |
| Work arrangement | HR records onsite, hybrid, remote or field. Attendance can stay off. A clock event or trip never changes this record. |
| Department | The worker's active position in this company. Spelling and case must match. |
| Worker type and term | The most recent agreement that has started, through its last day in UTC. An expired one cannot bring back an older agreement. |

Every filled rule must match. A missing detail fails that rule. Empty rules
cover the company. A topic code alone also covers the company. The profile
editor covers employee memberships, including contractors with that role.
It uses the first 100 people shown in the directory. HR must keep these
details current. After a suspension or role change, recheck the profile.

## What to watch for

- Use one topic code across related policies. The overlap check only
  compares matching nonempty codes, dates and audience rules. It cannot
  read the wording or spot conflicts across different codes. It reserves
  the old end date while a replacement can still be cancelled.
- A new version replaces the entire old version, even if fewer people
  qualify. Use separate policies for groups that need different rules.
  Restoring copies the earlier audience and wording for a fresh review.
- The [database](../src/easehr/database/migrations/versions/0043_policy_eligibility.py)
  checks the signed-in company and reader for both file access and future
  search. The [API](../src/easehr/modules/organisations/policies.py) binds
  the audience to the encrypted text. Changing those rules in storage
  breaks verification. Rule codes and profile fields are stored as database
  metadata. Keep personal and sensitive information out of the codes.
- No AI model receives policy text here. This phase sets the access rules
  that future search will need. It never changes payroll or leave balances.

After building the web app, run the [policy tests](../tests/test_policy_library.py)
with the disposable test database.

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "policy_library or eligibility or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```
