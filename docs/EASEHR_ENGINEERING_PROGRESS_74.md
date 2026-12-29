# What happens after sign-in

Your account is yours. A company is a shared space for its staff. You can
join several companies with one account. Each company decides what you
can see there.

- **No company yet** — choose **Register a company** if you are the owner,
  or **Join a company** if your employer sent a code.
- **One company** — EaseHR opens its dashboard. Use **All companies** to
  join another company or register one.
- **Several companies** — choose the one you want to work in.
- **Account security** opens your browser list and sign-out controls.

A pending invitation notice appears only for a sent, unexpired invitation
to your verified address. The notice does not reveal the company or role.
Enter the emailed code to review the invitation before accepting.

## Register as an owner

1. Choose **Register a company**. If prompted, open **Account security**,
   sign out and choose **Add a passkey**.
2. Use the account ID saved at signup. [Register two separate device-bound
   passkeys](EASEHR_ENGINEERING_PROGRESS_23.md#add-a-passkey). Keep the spare safe.
3. Sign in with a passkey. Within five minutes, choose **Register a company**,
   enter your company name and display name and send the company code.
4. Verify the code from the postmaster mailbox. On WSL, open Mailpit.
   If the five-minute check expires, sign in again and choose **I already
   have a company code** while the code is valid.

## Why a second signup does not work

EaseHR treats upper and lower case as the same email address. A second
signup cannot change your password or create another account. The signup
page gives everyone the same reply so it does not announce who has an
account. An existing address gets no new setup code. Choose **Back to sign
in** if you have already registered.

Migration `0063_account_welcome` adds the invitation check and stops
duplicate signup before email delivery. PostgreSQL still enforces uniqueness
if two requests arrive together. The server checks ownership permissions
again on each request. The browser cannot grant access.

[Return to the WSL walkthrough](WSL_LIVE_RECRUITMENT.md).
