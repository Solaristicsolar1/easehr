# Phase 6.4 — Choose a company and invite people

[Desktop](screenshots/companies-light.jpg) · [Phone](screenshots/companies-mobile.jpg) · [Invitation form](screenshots/company-invites.jpg)

Ada works with two companies. Her access at one does not carry over to
the other. After signing in she picks the company she wants to work with.
These screenshots use fictional examples. The running page reads the
signed-in account's actual local memberships.

## Try it locally

Build the website and start the [local account server](EASEHR_ENGINEERING_PROGRESS_23.md).
Use disposable accounts and separate browser profiles for Ada and Ben.
Keep [Mailpit](http://127.0.0.1:8025) private. It catches local messages.
This exercise cannot prove legal authority over a real business.

1. Sign in at [EaseHR](http://localhost:8765/) and choose **Choose company**.
   The [company page](http://localhost:8765/companies) lists active memberships.
   An empty list is normal for a new account. Use **Account** to sign out.
2. For registration, Ada needs two separate non-syncable passkeys already
   registered. Sign in with one of them. Company setup, invitation work
   and joining require a sign-in less than five minutes old. If necessary,
   sign out and sign back in. Loading the page cannot refresh this proof.
3. Select **Register a company**. Enter Green Farm and Ada’s display name.
   The server takes the domain from Ada’s verified email. It sends a
   company code to the domain’s postmaster. A postmaster cannot approve
   their own registration. In Mailpit, check the applicant and company
   before using the code. Enter it within 30 minutes. A new sign-in can
   resume through **I already have a company code**.
4. Verification creates the company and its first Root Owner together.
   Save the employee number. Select Green Farm, then **Manage invitations**.
   Add Operations as the department and Assistant as the job title.
5. Propose an Employee invitation for Ben’s test address. A manager is
   optional. Use a membership ID from this company. Where your directory
   shows manager roles, the field suggests matching managers. Open the
   pending proposal and check the person, email, job, access role, manager
   and proposer before choosing **Approve and send**.
6. In Ben’s browser, sign in with the exact invited address. Choose
   **Join with a code**. Enter the invitation code and review the domain,
   company, job and access level before selecting **Accept and join**.
   Save the employee number. The code works once. Joining or creating a
   company ends the person's other browser sessions.

## Who can do what?

| Action | Allowed person |
| --- | --- |
| Add or archive a position | Root Owner |
| Propose an employee | Root Owner or HR |
| Propose a manager, HR, administrator or security reviewer | Designated security reviewer |
| Approve an invitation | Root Owner |
| Cancel an open invitation | Root Owner or the proposer |
| Accept an invitation | The invited account with the required sign-in strength |

The owner may approve their own ordinary employee invitation. Powerful
roles require two people and the invited person needs the strong passkey
sign-in too. See [first reviewer setup](EASEHR_ENGINEERING_PROGRESS_15.md).
Invitations cannot grant ownership. Proposals last 48 hours and sent codes
last 24 hours. Archiving cancels affected open invitations. It keeps the
positions of current workers intact.

The directory shows at most 100 people. An employee sees only their own
record. A manager with strong proof sees their team. Other views depend on
the server’s access checks. The time off preview stays separate.

## Developer checks

The [company screen](../web/src/pages/companies.tsx) uses JSON POST requests
to the [account server](../scripts/serve_accounts.py) under
`/api/v1/companies/`. The browser sends the session cookie and the current
session ID in `X-EaseHR-Session`. Keep both out of logs. The ID prevents an
old tab from submitting under a new account. Never put invitation codes
in links or browser storage.

| Operations | Purpose |
| --- | --- |
| list, directory | Find memberships and check directory access |
| register, verify | Request and prove mailbox access |
| manage, position, archive | Review pending work and manage jobs |
| invite, approve, cancel | Control proposals and delivery |
| preview, accept | Check and use the invitation |

Build first, then run from the repository root

```sh
(cd web && npm test && npm audit)
EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test
```

The [onboarding tests](../tests/test_onboarding.py) use a temporary database,
test sessions, captured mail and Chromium. They check stale tabs, forged
roles, limited directories, approval and one-time acceptance. Registration
and hardware sign-in have their own [account tests](../tests/test_account_web.py).
