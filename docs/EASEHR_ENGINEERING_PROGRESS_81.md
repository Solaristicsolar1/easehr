# Choose your second sign-in method and open the owner dashboard

A founder needs a password and one more way to prove who they are. The
second factor protects the account if someone learns the password.

## Update your WSL installation

Stop the launcher with Ctrl+C. Keep your existing account, database and keys.

```bash
cd ~/projects/easehr
git switch fix/live-signup
git pull --ff-only origin fix/live-signup
uv sync --locked
docker compose up -d --wait postgres mailpit
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

Open [EaseHR](http://localhost:8765/). Use localhost for every sign-in.
Keep the server and frontend on the same version. Migration 0067 adds the
owner dashboard function. It does not erase accounts or change roles.

## Already have a company?

Sign in as usual. Select your company if you have several. Your **Company
snapshot** shows active memberships including you, positions, active locations,
pending invitations and vacancies awaiting review. Select **Refresh totals**
to read the latest numbers.

Open **View and add positions**. Enter a department such as Operations and
a title such as Coordinator. Click **Create position**. Refresh and check the
count. The list shows up to ten active positions sorted by department and
title. Creating a position does not post a vacancy, invite a worker or grant
permissions. Duplicate entries do not reactivate archived positions.

You can keep Google Authenticator. To move to a key, open **Account security**
and choose **Add a passkey**. After enrolling a key you must use a key for
sign-in. Codes cannot bypass it. This update has no switch back to codes.

## Starting a new company account

1. Choose **Create a company account** and request an email setup code.
   In local testing, find it in [Mailpit](http://127.0.0.1:8025/).
2. Enter that code and choose **Second factor**.
   - **Authenticator app** lets you scan a QR code with Google Authenticator
     or a compatible app. Save your backup codes privately.
   - **Passkey** lets the browser offer a device such as a phone or laptop.
   - **Physical security key** asks the browser for an external FIDO2 device.
     Use one with a PIN or biometric check. Browser choices vary. This request
     does not certify the model or physical origin of a key.
3. For either key choice, set a password, register the key and verify it
   within five minutes. Both prompts matter. The first creates the key and
   the second proves you can use it. A cancelled setup may leave a key on
   your device. If setup expires, request a new email code.
4. Sign in with your password and second factor. Use the **Passkey** sign-in
   tab for both types of key. Register the company and confirm its code.
   The person who confirms the company becomes its Root Owner.
5. Add a spare key and store it separately. Losing your only key before
   arranging recovery can lock you out, especially if you are the only owner.

## Security checks

The server checks the signed-in user and active owner membership for the
selected company. The snapshot returns counts and position names. It leaves
private files, candidate details and employee records out. Position creation
is rate limited and recorded. A second company cannot use the first company's
ID to read its snapshot or create positions.

For privileged actions such as managing invitations and opening agreement
history, register two device-bound passkeys and sign in with one. A synced
passkey works for routine access and does not count toward that pair.
The second spare key is a safeguard for these actions, not a second login
prompt. Existing employee invitation policies still apply.

The automated checks use a virtual WebAuthn authenticator. Try your actual
phone, laptop or security key on WSL before relying on it for a live demo.
