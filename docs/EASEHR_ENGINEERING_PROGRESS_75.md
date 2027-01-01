# Two ways to start using EaseHR

Use [EaseHR](http://localhost:8765/) in a private browser profile. Local
mail goes to [Mailpit](http://127.0.0.1:8025/). Anyone who can open that
inbox can see the messages. Use fictional addresses on this local build.

## If you own the business

1. Choose **Create a company account**. If you already registered, choose
   **I already have an account** and sign in instead.
2. New users verify their work email, set a password and link an
   authenticator app. Scan the QR code and enter the six digits.
3. Store the recovery kit privately. Select **Continue**.
4. Wait for the next six-digit code. Sign in with your password and the
   new code. If you already enrolled a passkey, use that passkey to sign in.
5. Enter the company name and your display name. Verify the company code
   sent to the domain postmaster within five minutes of signing in.
   EaseHR opens your dashboard. If needed, sign in again and choose
   **Register a company → I already have a company code**.

You can register and see your own record using an authenticator. To manage
people or approve invitations, open **Account security → Add a passkey**.
Register and verify two device-bound passkeys and sign in with one of them.
Keep the spare in a separate safe place. Adding a key ends existing sessions.

## If your employer invited you

1. Choose **Join with an invitation**. Use the exact mailbox your employer
   invited. An existing user chooses **I already have an account**.
2. A new user receives a separate setup email if an active invitation
   exists. Enter that email setup code, link your authenticator, save the
   recovery kit and sign in with a fresh code.
3. Enter the **invitation code** from the original message. Check the
   company, domain, job and role. If they look wrong, stop and ask HR.
4. Choose **Accept and join**. Your dashboard opens. You never need
   to register your employer as a new company.

Email setup proves you control the mailbox. Only an approved invitation
can add you to a company. Expired, cancelled or reused codes cannot grant
access. An existing user can accept another company's invitation without
a second account.

## If your codes were exposed

For an authenticator account, open **Account security → Replace recovery
codes**. Use your password and the next six-digit code from the app.
The old kit stops working immediately. EaseHR signs out every browser,
records the change and attempts to send an alert. Save the replacement kit
before closing the page. The download is a plain text file. Use a private
device, move it into a password manager and delete the downloaded copy.
Avoid shared printers, screenshots and synced downloads.

If the QR code or setup key was exposed too, replacing recovery codes
alone cannot protect the authenticator. Replace the authenticator with
trusted help. For local tests, use a fresh fictional account.
After passkey enrollment, authenticator codes and recovery kits cannot
replace the passkey. Use a spare key or supervised recovery.

## What the company controls

The owner can open **Manage invitations → Security for employee invitations**
and require two device-bound passkeys. This applies to pending and future
employee invitations when reviewed or accepted. Otherwise employees can
join with authenticator MFA. Privileged invitations always require the
stronger check. The setting leaves existing members unchanged.

Migration `0064_join_policy` stores this choice per organisation. The
database checks the current owner, recent authentication and the invitation
recipient. The old onboarding function is private. Downgrade is blocked
while any company requires the stronger invitation check.

The browser tests use virtual WebAuthn keys. Two distinct credentials that
cannot be synced do not prove the owner stored them on separate physical
devices. Test both real devices before relying on them.
