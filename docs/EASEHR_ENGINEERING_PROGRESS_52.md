# 6.12C.1D — Who checks a policy before it goes live?

Imagine HR writes a rule about a school gate. One school wants the owner to
check it. Another wants the safety team to read it first. Each school can
choose its own review steps.

## Choose a route

Sign in as Root Owner with a fresh passkey. Enable company policies in file
permissions. Open **Policy library**, then **Change approval route**.

| Route | What happens |
| --- | --- |
| Root Owner only | HR writes the policy. The owner approves it or sends it back. This is the default for existing and new companies. |
| Security then owner | A designated security reviewer checks the draft and sends it back or passes it to the owner. Only the owner can publish. |
| Security then owner + emergency | Normally both checks apply. The owner can skip the first check for a short emergency notice under the limits below. |

Save the route before HR submits a draft. Finish or return every pending
review before changing it. This stops someone from quietly removing a step
while a draft is waiting. Each company has one route at a time.

## Try a normal review

1. Pick **Security then owner**. Make sure a designated security reviewer
   is available. An ordinary admin cannot do this check.
2. As HR, submit a fictional policy. Check that an employee cannot see it.
3. As security reviewer, open **Review pending policies**. Read the text,
   dates and audience. Choose **Return to HR** or **Send to Root Owner**.
4. As owner, open **View versions**. Check the security review time, then
   approve. An eligible employee can now read it once the start date arrives.

If the reviewer loses permission before the owner approves, the final check
fails. Return the draft and submit a fresh version for another review.
A security review alone never publishes a policy.

## Try an emergency notice

Suppose a burst pipe closes the front gate. Choose the emergency-enabled
route first. HR creates a **new** notice, leaves the start date blank and
sets expiry to tomorrow in UTC. The owner can choose **Approve emergency
notice**, pick a reason, enter a fictional incident code like `INC-102`,
then confirm. Check the published notice as an employee.

- The option works only for a first version starting now and expiring
  by midnight UTC seven calendar days from today. It cannot replace an
  existing policy or override a rejection, an overlap or an audience rule.
- A security reviewer who has already signed off sends the notice through
  normal approval. The owner must always be a different person from HR.
- The database records the route, decision makers and times. HR and the
  owner can see the incident code and reason in history. Employees see the
  notice without these fields. Codes are stored as plain metadata. Keep
  names, health details and secrets out of them.
- The code is a reference for later investigation. EaseHR does not verify
  tickets with an outside service. The owner can withdraw the notice early.

## How to check the work

Use the [WSL guide](WSL_LOCAL_TESTING.md). After building the web app run

```bash
EASEHR_TEST_WEB=1 UV_LOCKED=true PYTEST_ADDOPTS='-k "policy_library or eligibility or file_access or migrations_match_models"' bash scripts/db_roles.sh test
```

The [database rules](../src/easehr/database/migrations/versions/0044_policy_reviews.py)
check the company, live role and exact version on each decision. The
[API](../src/easehr/modules/organisations/policies.py) verifies encrypted text
before committing. The [tests](../tests/test_policy_library.py) use fictional
people. Notifications and employee acknowledgements come next.
