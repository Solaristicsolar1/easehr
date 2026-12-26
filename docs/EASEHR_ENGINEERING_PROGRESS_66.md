# Phase 6.12E.7 — Send an approved invitation to Mailpit

> [Interview scheduling](EASEHR_ENGINEERING_PROGRESS_67.md) now adds a private reply code and local address below the approved message.

Mailpit is a practice inbox on your computer. Use fictional addresses
ending in @example.com, @example.org or @example.net. Keep Mailpit on
loopback with forwarding turned off. Anyone who can open this shared
inbox can read the messages. Never use real candidate data.

## Try the full flow

1. Follow [WSL setup](WSL_LOCAL_TESTING.md) through migration
   `0057_interview_delivery`. Use the local Compose stack with Mailpit
   running. No new credentials or AI provider are needed.
2. [Apply with a fictional email](EASEHR_ENGINEERING_PROGRESS_63.md).
   As the assigned HR reviewer, [save and approve an invitation](EASEHR_ENGINEERING_PROGRESS_65.md).
   Add a private note that you can recognise. Check the invitation text
   separately. Whatever you type into the invitation will appear in Mailpit.
3. Sign in again with your passkey if more than five minutes have passed.
   In **Review applications**, check the name, email and approved wording.
   Approval alone leaves the message unsent.
4. Tick the separate send confirmation and select **Send to Mailpit**.
   Open [Mailpit](http://127.0.0.1:8025/) and find **EaseHR practice interview
   invitation**. Check the address and body. The private review note,
   CV and application details should be absent.
5. Refresh applications and open **Delivery history**. Check the version,
   time and outcome. Reopening a review does not recall a message or reset
   the attempt count.

## What the message means

| Status | What to do |
| --- | --- |
| Accepted by Mailpit | Open Mailpit to see the captured message. Further sends are blocked. |
| Send failed | The connection failed before submission or SMTP explicitly rejected the message. Check Mailpit, confirm again and select **Retry in Mailpit**. |
| Delivery unconfirmed | The attempt may still be running or the reply may have been lost. Refresh and check Mailpit. EaseHR blocks another attempt to avoid sending twice. |

For a retry exercise, use a fresh fictional application. After approval,
stop only the practice inbox with `docker compose stop mailpit`. Attempt
delivery once. Run `docker compose start mailpit`, wait for the inbox to
open and retry. There are at most three attempts per application, including
the first. There is no automatic retry or manual override for an uncertain
outcome. Use a new fictional application for further practice.

## Why two clicks cannot send the same invitation twice

- [The screen](../web/src/interview.tsx) submits the version, fingerprint,
  next attempt number and confirmation. HR cannot replace the recipient
  or message through the send request.
- [PostgreSQL](../src/easehr/database/migrations/versions/0057_interview_delivery.py)
  checks the company, assigned reviewer, fresh passkey, vacancy, application
  age and latest approved version. It locks the application and reserves
  one attempt. A second tab using the same attempt number is refused.
- [The service](../src/easehr/modules/organisations/interviews.py) commits
  the reservation before calling [local SMTP](../src/easehr/integrations/email/smtp.py).
  A change after that point cannot cancel an in-flight send. A crash even
  before SMTP starts can leave an uncertain result. This trades a possible
  missed message for protection against duplicates.
- The database records the reviewer ID, approval version, attempt times
  and outcome. It keeps no second copy of the invitation in the delivery
  history. Application cleanup also removes the history. Mailpit has its
  own storage and cleanup.

This checks local SMTP acceptance. It cannot show whether a candidate
received, opened or replied to an email. Real delivery needs separate
provider setup, monitoring and a way to resolve uncertain results.
