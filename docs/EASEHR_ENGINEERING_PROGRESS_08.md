# Phase 5.5 — Sign in and manage browsers

See [Security activity](EASEHR_ENGINEERING_PROGRESS_13.md) to review login warnings.

Use fake accounts on a trusted computer. This is a local test. Signing in
lets you manage browser sessions and view your [company directory](EASEHR_ENGINEERING_PROGRESS_10.md). It gives you no access
to employee files.

A session is like a numbered ticket. Your browser keeps the ticket in a
cookie. EaseHR keeps a fingerprint of the number in PostgreSQL. When you
sign out, EaseHR removes the record. Even a copy of that ticket will fail
the next time someone tries to use it.

## Try it

1. Use [local signup](EASEHR_ENGINEERING_PROGRESS_14.md) to set up a test account with an
   [authenticator app](EASEHR_ENGINEERING_PROGRESS_06.md). There is no
   public signup yet. Keep the existing MFA database role and encryption key.
2. Follow the [local startup steps](EASEHR_ENGINEERING_PROGRESS_07.md#try-it-on-your-computer).
   Run the migration through `0010_login_sessions` before starting the server.
   Use a separate browser profile. Stop untrusted local servers first.
   Cookies for localhost can travel to other ports on the same host.
3. Open **http://localhost:8765/login** in current Chromium. Type your test
   email and password. If you use Google Authenticator or a similar app,
   type a fresh six-digit number and click **Continue**.
4. If you registered a passkey, leave the code blank. Click **Continue**,
   then **Use my passkey**. Follow the device prompt within three minutes.
   A code or a recovery code cannot replace that key. Register two separate
   keys and store the spare safely.
5. Sign in again in another browser profile. Refresh the first page and
   find both sessions. Browser names are guesses. End the other session,
   then refresh the second page. It should ask you to sign in again.
   If you see something unfamiliar, choose **Sign out everywhere**.

If sign-in keeps failing, wait five minutes before trying again. The account
allows five starts in five minutes, including successful attempts and
shared device checks. A used code will fail. Check the clock on your phone.

## What closes a session?

- After 15 minutes without an accepted session check, sign in again.
  Even with activity, a session ends after eight hours.
- Signing in again with the same account and cookie replaces that ticket.
  Only ten sessions can stay open. The oldest drops off first.
- Password changes, email or verification changes, suspension, changes to
  the active authenticator or recovery codes, and adding or removing a
  passkey cancel existing sessions. Signing out everywhere also cancels
  unfinished passkey requests. Closing a tab alone does neither.

## Security review

A stolen cookie can still work until it expires or is cancelled. The
browser hides it from page scripts (HttpOnly). Secure and SameSite=Strict
limit where it goes. The server also checks the host and origin and accepts
only JSON for changes. A device management approval cannot open a session.

The local setup relies on Chromium's Secure cookie exception for localhost.
Do not expose this service through a public preview. Before handling real
data, use a dedicated HTTPS host, limit traffic before expensive password
checks, and check company membership and permissions on every HR request.
Plan scheduled cleanup too. Expired records are rejected on use and cleared
when EaseHR next checks sessions for that account.

To test without creating a personal account, run
`bash scripts/db_roles.sh test`. The suite uses temporary databases and a
virtual security key. Test real hardware separately before rollout.
