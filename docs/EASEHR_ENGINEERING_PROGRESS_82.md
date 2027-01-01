# Find your way around the founder dashboard

Sign in at [EaseHR](http://localhost:8765/) and select your company. Check the
name next to **Root Owner** before you make a change. Use **All companies**
to switch. On a phone, tap the menu at the top of the screen.

## Try these steps

1. Open **Overview**. The counts come from your company database. A zero is
   normal for a new company. Select **Refresh totals** to check for changes.
2. Choose **Onboarding** to open the positions form. Enter a department and
   job title. Select **Create position**. This does not send an invitation.
3. Select **Invitation access** to find the controls for inviting staff.
   The company ID is available under **Settings**.
4. Choose **Employees** to see the people this sign-in lets you view.
   The active people count can be higher than the number of visible names.

## What the other links open

| Link | Task |
| --- | --- |
| Recruitment | Review vacancy proposals from HR. HR drafts the opening. |
| Attendance | Check company geofences, site access and attendance rules. |
| Leave management | Review leave policy and company holidays. |
| Company policies | Open the policy library and review submissions. |
| Documents | Review file access permissions. |
| AI Agent Centre | Open the existing agent activity briefing and review work that needs a decision. |

The links move to sections in the current workspace. Use **Overview** to
return to the top. The AI Agent Centre does not start a model call or send
a message just because you selected it.

## What a lock means

Your account still owns the company. Some tasks need a recent sign-in
with one of two registered device-bound passkeys. Select the locked link
for an explanation. Open **Account security** to manage keys. If you have
both keys already, sign out and sign in again with one. Open the protected
tool within five minutes. The server checks access again on each request.

The founder menu appears only when the server returns the owner snapshot.
Employees, managers and HR keep their existing role-specific workspaces.

## Update on WSL

Stop the launcher with Ctrl+C. From the project folder run the following.

```bash
git switch fix/live-signup
git pull --ff-only origin fix/live-signup
docker compose up -d --wait postgres mailpit
uv sync --locked
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

This screen uses the [owner dashboard from migration 0067](EASEHR_ENGINEERING_PROGRESS_81.md).
Keep your accounts and company data. No reset is needed.
