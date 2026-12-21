# Where we left EaseHR

Read this when resuming work. Update the checkpoint, open work and tests
with each phase. Use the branch containing this file and check its latest
commit and CI before continuing.

- **Last product feature** — [5.12A company locations](EASEHR_ENGINEERING_PROGRESS_19.md),
  commit `4ae2542`. A company can organise its sites. Nobody is clocking in yet.
- **Completed review** — [6.0 backend and frontend API audit](EASEHR_ENGINEERING_PROGRESS_20.md).
  The email verification contract now describes success and error replies.
  Most features still run only in the local practice app.
- **Design preparation** — [Impeccable and the palette](../DESIGN.md) are ready for 6.1. The new website is still planned.
- **Next** — 6.1 frontend foundation. Start with the same-origin setup and
  typed health and email verification client. Test failed and delayed replies.
  Keep the local practice app isolated.
- **Paused** — Resume [attendance at 5.12B](EASEHR_ATTENDANCE_ARCHITECTURE.md#delivery-sequence)
  within 6.11. Keep groups, imports, employee assignments, multiple sites,
  hybrid work, training, errands, device safety and disputes in scope.
  Attendance stays optional.

## Open milestones

| Phase | Goal |
| --- | --- |
| 6.2–6.5 | Design system, secure sign-in and recovery, company onboarding and dashboards by permission |
| 6.6–6.7 | Worker and contract history, documents and leave |
| 6.8–6.10 | Durable events, confidential complaints and contract reminders |
| 6.11 | Resume the attendance sequence above |
| 6.12–6.13 | Agent activity, morning briefing, safety tests and hackathon demo |

Keep the [worker and agent requirements](EASEHR_AGENTIC_ARCHITECTURE.md)
when planning these milestones. Build one working flow at a time. For each,
review permissions, test success and failure, document what changed, then
commit, push the feature branch and verify CI. Use fictional data and free
tools for the demo. Keep production rollout separate.

## Design tools

The project includes [Impeccable 4.13.16](https://github.com/pbakaus/impeccable/tree/509ebf43a9540fce3ce67f904ce05768db76649d/.agents/skills/impeccable)
under `.agents/skills/impeccable`, with the upstream license and notice.
Open this repository in a fresh Codex session and use `$impeccable`.
The launcher verifies engine 0.1.51 against its pinned checksums on first
download. No automatic hook is installed. Review changes before updating.
