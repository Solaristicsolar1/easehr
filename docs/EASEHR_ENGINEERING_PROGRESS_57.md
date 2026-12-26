# Phase 6.12C.5 — What would this policy change?

Imagine your company gives everyone ten vacation days. HR proposes fifteen
days for employees at one site. The extra days are easy to spot. The bigger
question is who would lose coverage when the new rule replaces the old one.

## Try it with a practice company

1. Follow the [WSL setup](WSL_LOCAL_TESTING.md) through migration
   `0048_policy_impact`. Enable the policy library and use fictional records.
2. As HR, submit a company-wide vacation policy. As Root Owner, open
   **View versions** and approve it through the normal review process.
3. As HR, open **View versions** and choose **Draft next version**. Change
   ten days to fifteen, set a work site code and submit for review.
4. Choose **Review impact** while the new version is pending. HR and the
   Root Owner can both do this with a fresh passkey sign-in.
5. Compare the two lines and the audience. If everyone loses coverage,
   check the site code and employee profiles. A missing site does not match
   a site-specific rule. Ask the owner to return the draft if it needs work.
6. Use **Refresh impact** after profile changes. Review the full text and
   follow your company's approval steps. The preview sends no messages
   and makes no change to anyone's policy access.

## Read the numbers

Suppose ten active employees match the current rule. Six of them also match
the draft, and two more people would join. The preview shows **2 newly
covered, 6 still covered and 4 losing coverage**. That gives eight covered
by the draft. Counts use today's active employee accounts and profile facts.
People can move or leave before a future start date. These counts describe
who matches the policy filters, not who qualifies for a legal benefit.

Only a current approved policy serves as the baseline. Returned, expired
and withdrawn versions are skipped. With no current version, the whole
proposal appears as added. A gap warning means the old rule expires before
the proposed start. A new version needs fresh acknowledgements.

## How the agent works

[PostgreSQL](../src/easehr/database/migrations/versions/0048_policy_impact.py)
checks the company, reviewer and exact pending version. It reads the filters
from the stored policies and counts matches without returning a staff list.
Small groups can still be identifiable. Keep this report private.

[LangGraph](../src/easehr/modules/organisations/policy_impact.py) runs three steps.

1. **Compare** finds removed and added lines. The screen also compares titles,
   filters and dates.
2. **Suggest** runs only for wording changes with local search enabled and
   the [optional English model](EASEHR_ENGINEERING_PROGRESS_55.md) installed.
   The model compares changed lines with four topics and can suggest one
   check for payroll, leave, attendance or safety. It can miss a change or
   pick the wrong topic. The comparison still works without the model.
3. **Advise** uses rules to flag coverage gaps, conflicts and follow-up work.
   A human makes the decision.

No Gemini key is needed. The model runs locally and this workflow sends
no drafts to Gemini. The graph stores no checkpoints. The report is a
snapshot. Existing approval checks still run when the owner acts.

**Practice question** — Version 1 is current. Version 2 was returned.
HR submits version 3. Which versions should the reviewer compare?
Look for the baseline assertion in [the tests](../tests/test_policy_library.py).
