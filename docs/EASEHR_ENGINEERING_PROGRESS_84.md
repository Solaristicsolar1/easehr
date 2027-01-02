# One workspace and permissions for specific tasks

When you sign in to EaseHR with one company, its workspace opens right away.
A new account can register a company or use an invitation. Once it belongs
to a company, the server blocks a second registration and a second invitation,
even if someone saved the code earlier. A suspended or ended membership
still counts. Older accounts with several companies keep their existing
memberships and can still choose between them. No records are deleted.

## Find your way around

As Root Owner, select **Employees**. Scroll to the end. You stay in Employees.
Select **Recruitment** to open a separate view. Browser Back returns to
Employees. Save work before switching views. An unfinished form can close
when you leave. On a phone, tap the current section at the top to open the menu.

## Give someone a task

A role is a person's usual job in EaseHR. A policy adds a short list of extra
tasks. Only the Root Owner can give these extra tasks to others.

1. Sign in with your password and authenticator. Open **Permissions** within
   five minutes. Sign in again if the security check has expired.
2. Select **Create policy**. Call it **Hiring coordinator**. Select only
   **Generate AI vacancy previews**, then **Save policy**.
3. Pick an active colleague from your company. Check their name and ID.
   Select **Assign policy**. If you're the only person, invite a colleague
   through **Settings** first. They must accept before you can assign tasks.
4. In another browser profile, have that colleague sign in and check
   **Assigned tasks**. Use a fictional job brief. If enabled for this company,
   the selected provider receives the brief. Keep personal details out.
5. Select **Revoke** on the owner screen. The next request for that extra
   permission is blocked. Refresh the colleague's screen to update the menu.
   Removing a policy leaves rights from their role and other policies in place.

A preview gives you draft text. Publishing a job, opening applications and
sending invitations still have their own checks. The agent cannot give
itself extra permissions.

## How different companies could use this

- A small shop can keep the standard roles and skip custom policies.
- A bank can let a planner see the active headcount without this permission
  revealing names. That count covers the whole company.
- A property firm can let a coordinator view job titles and departments.
  Creating positions is a separate choice.

These four choices are the first release. Salary, medical files, branch-only
access, temporary grants and custom approval chains are outside this release.
The assignment menu uses the current directory page of up to 100 members.
The positions list shows up to 100 active positions. Larger deployments need
search, paging and an access review before rollout.

## Security and setup

The server checks the signed-in user, company, membership and permission.
Changing a member's role, position or suspension clears their extra grants.
Creating, assigning, revoking and deleting policies and creating delegated
positions write a database audit entry. Deleting a policy removes all its
assignments. Create a replacement policy to change the list of actions.

Back up PostgreSQL and stop the local launcher. From the project folder, run

```bash
uv run --locked alembic upgrade head
(cd web && npm ci --ignore-scripts && npm run build)
bash scripts/start_recruitment.sh
```

Open http://localhost:8765/ and sign in. The database revision is
0069_company_access. The migration refuses to roll back once permission
history exists. Keep your backup safe.
