# Phase 1.1 — Try EaseHive HR with a real inbox

Mailpit is a private practice mailbox on your computer. Resend can deliver
actual email to people you choose. The usual launch command still uses Mailpit.
The new name and logo leave your database, existing logins and environment
variable names intact.

## 1. Check the sender

Wait for Cloudflare to show **Active** and for Resend to show **Verified**
for sending from `easehivehr.com.ng`. Check the nameservers from WSL.

```bash
dig NS easehivehr.com.ng +short
```

Look for `bjorn.ns.cloudflare.com` and `stevie.ns.cloudflare.com`. If you
still see `host-ww.net`, check the saved custom nameservers at DomainKing.
Leave Resend's CNAMEs on DNS only. You can send signup codes without hosting
a website or setting up a receiving mailbox. Disable email link and open
tracking for these sensitive messages. Check your Resend plan and usage first.

## 2. Update an existing WSL installation

Stop the old launcher with Ctrl+C. Keep your database, keys and private files.
For a new machine follow [local setup](WSL_LIVE_RECRUITMENT.md) first.

```bash
cd ~/projects/easehr
git switch fix/live-signup
git pull --ff-only origin fix/live-signup
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic current --check-heads
(cd web && npm ci --ignore-scripts && npm run build)
```

This change adds no migration. If the database is behind, follow the setup
guide and back up before upgrading.

## 3. Keep the key private

Create a sending-only Resend key limited to this domain. In WSL run

```bash
umask 077
touch .env.resend
chmod 600 .env.resend
git check-ignore .env.resend
nano .env.resend
```

The ignore check should print `.env.resend`. Put only these two lines in that
file. Replace both placeholders privately. Save with Ctrl+O, Enter and Ctrl+X.

```dotenv
EASEHR_RESEND_API_KEY=replace_with_your_sending_key
EASEHR_RESEND_RECIPIENTS=your-address@gmail.com
```

Use one to five consenting addresses separated by commas. Include every
recipient needed for the test, including the owner. Use lowercase addresses.
Keep the key out of chat, screenshots, the browser, Git and command history.

## 4. Try one signup

```bash
bash scripts/start_recruitment.sh --resend
```

1. Open http://localhost:8765/ on the same PC. Use a fresh email from the list.
   Existing accounts should sign in. Signup never resets an existing account.
2. Check the inbox and spam folder for the EaseHive HR signup code from
   `noreply@easehivehr.com.ng`. Enter the newest code within 15 minutes.
   Complete authenticator setup and save your recovery codes privately.
3. Use personal email registration for a Gmail founder. Company domain proof
   goes to the domain's postmaster and needs that approved inbox.
4. For invitations, add a second test inbox to the file and restart. Approve
   one employee invitation. Open it in another browser profile on the same
   PC. Enter the separate code there. A localhost link on a phone or another
   computer points to that device, so remote onboarding needs hosting first.

## If nothing arrives

Check the exact address, sender verification, key permissions, usage and
Resend's email log. A provider acceptance means the request was received.
It does not prove inbox delivery. Signup gives the same reply for blocked and
existing addresses to protect privacy. A failed send rolls back its new code.
Check the log before trying again. Avoid repeated submissions.

The account server allows 20 attempts per run, including failed requests.
Restarting resets that counter. It is not a billing limit. The server makes
one attempt and never switches to Mailpit after a provider error. Resend
processes the recipient, message and codes. Use only consenting test inboxes.

The flag covers signup, company proof, approved invitations and direct
authenticator and ownership alerts. Candidate codes, interviews, the separate
mail worker and command-line tools still use Mailpit. Stop with Ctrl+C and
run `bash scripts/start_recruitment.sh` without the flag to return to practice.

## Engineering checks

The focused checks covered 77 backend and browser cases and 19 web unit
tests. They included mobile founder navigation, a real local Mailpit capture,
mocked Resend responses, blocked recipients and rollback of an undelivered
signup code. The production web build passed. Live Resend delivery remains
an inbox test for the domain owner.
