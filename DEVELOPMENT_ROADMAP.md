# EaseHive HR development roadmap

## Phase 1 — Make the first day work

1. **Account email.** The [local Resend option](docs/EASEHR_ENGINEERING_PROGRESS_87.md)
   is ready for a controlled inbox test. Confirm DNS and sender verification first.
2. **Owner milestone.** Sign up with a new address, set up the authenticator,
   save recovery codes privately and register one company. Check that a second
   company cannot be created with that same identity.
3. **Employee milestone.** Create a position. Ask the onboarding agent to prepare
   an invitation, review it as the owner and approve it. Join in another browser
   profile. Check expired, reused and cancelled invitations and company isolation.
4. **Reliable delivery.** Prepare a public HTTPS origin before an off-machine pilot.
   Add durable send tracking, signed webhook verification, replay protection,
   bounce and complaint suppression and a shared sending budget. Review
   delivery of queued security notices and recruitment messages separately.

Use fictional employee details and consenting inboxes. Record what worked,
what failed and what changed before moving on.

## Next milestones

- Test company policy answers against current approved documents. Check citations,
  access boundaries and what happens when a policy changes.
- Demonstrate the recruitment agent from a reviewed vacancy to a booked interview.
- Review agent permissions, human approvals and the audit trail before a wider pilot.
