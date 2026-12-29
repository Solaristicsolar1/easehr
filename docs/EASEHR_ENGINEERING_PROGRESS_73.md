# First-time authenticator setup

You do not need an EaseHR code before you start. Your phone makes its first
code after you link it to EaseHR. This extra check helps protect you if
someone learns your password.

## Try it on WSL

1. Open [the local account page](http://localhost:8765/) and choose **Create a company account**.
2. Open [Mailpit](http://127.0.0.1:8025/) and enter the long email code in EaseHR.
3. In Google Authenticator, tap **+** and **Scan a QR code**. Point the phone
   at the square on your computer. Enter the six digits from the app and a
   new password in EaseHR. If the digits change, use the newest ones.
4. Save the ten backup codes in a password manager.
   Continue to [owner passkey setup](EASEHR_ENGINEERING_PROGRESS_75.md).

If you cannot scan, choose **Can’t scan? Show setup key**. Select **Enter
a setup key** in your app, give the account a name and choose **Time based**.
You can type the key or use **Copy key** on a trusted device. Clipboard
history can keep copies, so prefer scanning and clear any copied key.

## What stays private

The QR code and the manual key contain the same secret. Anyone who copies
either can generate your six digits. Never share a screenshot of this step.
EaseHR builds the QR code locally and draws it in the browser without
sending the secret to an image service.

The ten-minute timer limits unfinished setup. The server checks the deadline
even if the browser clock is wrong. After expiry, remove the unfinished
entry from your app and start again with a new email code. If you already
finished signup and exposed the secret, contact security to replace the
factor. Waiting ten minutes will not revoke an active authenticator.

[Continue the recruitment walkthrough](WSL_LIVE_RECRUITMENT.md).
