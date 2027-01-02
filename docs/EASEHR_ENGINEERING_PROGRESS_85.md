# Who can do what, and where?

Open **Permissions** as the Root Owner. Sign in again if your five-minute
security check has expired. The choices here add to a person's usual role.

## Try an approval with two accounts

1. As the owner, open **Onboarding**. Make sure Sales has an active position.
2. Open **Permissions** and select **Create policy**. Name it Sales coordinator.
3. Choose **One department** and **Sales**. Tick **Create job positions**.
   Leave **Require owner approval for new positions** checked.
4. Save and assign the policy to a colleague. Check the name and ID.
5. Ask that person to sign in separately. Under **Assigned tasks**, choose
   Sales, type a new title and select **Submit position**.
6. Back in the owner account, select **Refresh requests**. Check the person,
   department and title. Approving adds the position. Rejecting closes the
   request. Neither action hires a person or publishes a vacancy.

A small shop can untick the approval box to let a trusted person create
positions directly. A bank should check every policy the person has.
A second policy allowing direct creation for Sales will let them skip
this review. Existing direct grants stay direct after the upgrade.
Revoking the policy assignment cancels pending requests tied to it.

## What each scope covers

| Scope | What can be delegated |
| --- | --- |
| Whole company | Active headcount, listing positions, creating positions and AI vacancy previews |
| One department | Headcount for active positions in that department, listing positions and creating positions |
| One work site | Headcount for current primary site assignments only |

A property company can give a branch coordinator a site count. That number
doesn't tell you who clocked in today. It excludes child sites, extra sites,
remote workers without that assignment and outdated assignments. If attendance
is off, the site count is zero. Check assignments again after a site or
attendance policy changes. Department names come from active positions.

Multiple grants combine. A person who belongs to two allowed groups counts
once. A company-wide grant can expand a smaller one. An access policy never
limits an existing HR role. The directory and positions lists still have a
100-person or 100-position display limit. Review those limits before a large rollout.

## Turning vacancy AI off

Choose **Pause previews** to block new AI vacancy drafts for this company,
including HR and the owner. If the switch is still paused when a draft returns,
EaseHR withholds the answer. A pause cannot recall a brief already sent.
Use fictional details. **Resume previews** restores the permission check.
A configured provider and the server's company allowlist still apply.

This switch starts enabled to preserve existing access. It affects vacancy
previews only. Other agents have separate controls. The agent cannot approve a
position or publish a vacancy through this feature.

## Update on WSL

Stop the launcher. Back up PostgreSQL and keep your existing keys private.
From the project folder, run

```bash
git pull --ff-only origin fix/live-signup
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

Open http://localhost:8765/. For a live Groq test, use
`bash scripts/start_recruitment.sh --groq COMPANY-UUID` in place of the last
command, with your company's full ID. The API key stays in the local environment.

Migration 0070_scoped_tasks refuses rollback once new policy, approval or
AI settings history exists. Rolling back could silently expand access.
