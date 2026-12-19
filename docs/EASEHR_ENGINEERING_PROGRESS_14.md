# Phase 5.7 — Start a company and invite your first employee

Ada starts Green Farm. She needs to show she controls her work email,
set up a second sign-in check and get approval from the person who
manages company email. Ben joins only after the owner approves an
invitation and Ben accepts it from his own account.

**Local exercise only. Use made-up addresses and test devices.** Mailpit
catches all the messages in one inbox. Anyone with access to that inbox
can see the codes. This exercise cannot establish legal authority or prove
ownership of a real company.

## Get ready

For an automated practice run, use `bash scripts/db_roles.sh test`. It
uses temporary databases and Mailpit. For a manual exercise, use your
existing local database roles and [MFA key](EASEHR_ENGINEERING_PROGRESS_06.md).
Stop older servers and back up the database and key separately. On the
same trusted computer as your browser, run these commands.

```sh
uv sync --locked
docker compose up -d postgres mailpit
uv run alembic upgrade head
uv run uvicorn easehr.modules.authentication.passkey_app:app --host 127.0.0.1 --port 8765 --no-proxy-headers --no-access-log
```

Check that migration 0016 applied. Use **http://localhost:8765/onboarding**
in a current Chromium browser. Keep the service private. Avoid unrelated
local servers and use separate browser profiles for Ada and Ben. Check
[Mailpit](http://127.0.0.1:8025) for each message. Onboarding sends its
messages directly. The separate worker handles queued security alerts.

## 1. Create an account

1. Choose **New account** and enter `ada@example.com`. Send the setup
   code. Copy the 64 characters from the email into the page within
   15 minutes. This step cannot replace an existing account.
2. Select manual setup in Google Authenticator or another compatible
   app. Give it a name, enter the displayed key and choose time-based
   codes. Keep the key private. Anyone who copies it can generate codes.
3. Within ten minutes enter a unique password of 15 to 128 characters
   and the six digits shown on the phone. Five incorrect codes end the
   attempt. If you leave halfway through, wait for setup to expire and
   start again. A fresh email can be requested once per minute.
4. Save the account ID and ten single-use backup codes privately before
   leaving. Creating the account gives no company access. Wait for a
   fresh number before signing in.
5. For Ada, follow the [passkey steps](EASEHR_ENGINEERING_PROGRESS_07.md)
   with that account ID. Register two separate non-syncable keys. After
   the first key the old authenticator and backup codes cannot sign in.
   Keep the spare somewhere safe. [Sign in](EASEHR_ENGINEERING_PROGRESS_08.md)
   with the password and one registered key.

## 2. Register Green Farm

Choose **Register company**. Enter Green Farm and Ada's display name.
The server gets the domain from Ada's verified email. It sends the company
code to `postmaster@example.com`. A postmaster address cannot approve
itself. In this exercise, play the postmaster and check the company name
and applicant before sharing that specific code with Ada. Never share
a personal setup code, password, authenticator number or private key.

Ada enters the company code within 30 minutes. The company and its first
Root Owner are created together. Each exact domain can register once.
Old companies with no verified domain require a separate migration review.
An ordinary signup cannot claim an existing organisation.

If a step is refused, check the sign-in time. Company actions and joining
need a sign-in less than five minutes old. Sign in again if necessary.
Creating or joining a company ends other browser sessions for that person.

## 3. Prepare the job and invitation

- In **Invite staff**, select Green Farm. Add Operations as the department
  and Assistant as the job title. A position is a department and title
  pair. Add another pair for another job. Archiving removes the pair
  from new choices and cancels its pending invitations. Existing employees
  keep their assignments. Add the same pair to restore it.
- Enter `ben@example.org`, Ben's display name and the Employee role.
  Optionally add a current manager's local membership ID from the same
  company. Select **Propose invitation**. Check the pending request.
- The owner reviews the address, role and job and selects **Approve and
  send** within 48 hours. HR can propose employees only. The owner can
  propose and approve their own requests, including privileged roles.
  This is owner approval and recipient consent. It does not require
  two independent staff approvers.
- The owner can cancel pending invitations. HR can cancel their own.
  If a mistake is found, cancel the request and issue a corrected one.
  Invitations cannot create another Root Owner or change an existing role.

## 4. Ben joins

Ben creates an account with the invited email or uses an existing account.
He signs in, opens **Join team** and enters the separate invitation code
within 24 hours. He checks the company domain, name, job and access role
against trusted records, then chooses **Accept and join**. Previewing
does not spend the code. Acceptance works once and shows a company-specific
employee number. Ben can now see Green Farm in **Show my companies**.

| Incoming role | Required sign-in |
| --- | --- |
| Employee | Password and enrolled MFA |
| Manager, HR or Administrator | Password and one of two registered non-syncable keys |
| Administrator with security review powers | Same strong sign-in. This role also reviews recovery requests and security incidents. |

## Security review

- Code fingerprints are stored separately by purpose. The temporary
  authenticator secret is encrypted. New passwords use Argon2id. A
  failed signup cannot change someone else's password or authenticator.
- PostgreSQL checks the invitation, email, company, owner, issuer,
  position and optional manager before joining. It serialises competing
  acceptances. Removing the issuer's or approver's passkey, changing
  their password, or suspending their membership cancels pending approvals.
- A setup code can be stolen. Take mailbox compromise seriously. The
  shared test inbox cannot simulate independent approval. Production
  needs separate domain and legal checks, a policy for shared domains,
  independent review of privileged invitations, reliable delivery,
  retention limits for invitation data and real hardware testing.
- If an email arrives but the request failed to commit, the code may be
  unusable. Check the pending list before retrying. A downgrade refuses
  to discard registered companies or unfinished signup records.
