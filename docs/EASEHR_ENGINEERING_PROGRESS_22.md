# Phase 6.2 — Explore a team’s time off

[Desktop](screenshots/workspace-light.jpg) · [Dark theme](screenshots/workspace-dark.jpg) · [Phone](screenshots/workspace-mobile.jpg)

Amara manages a fictional team of 12 people. She wants to see who will
be away next week before she answers a leave request. This demo always
starts on Monday, June 15, 2026. It uses calendar days, including weekends.

## Open the demo

Build the website and start the local server using the
[Phase 6.1 guide](EASEHR_ENGINEERING_PROGRESS_21.md). Open
[the workspace](http://127.0.0.1:8000/preview). You can skip the mail
worker for this page. The original verification page stays at the root.

## Try a decision

1. In **Overview**, find Sunday, June 21. Ten people are available.
2. Choose **Pending review**. Search for Ada. Open **Review**.
3. Choose **Approve**. Return to **Overview**. Nine people are now
   available on Sunday. Choose **Next week** to see June 22 and 23 too.
4. Choose **New request**. Try adding June 23–24 for Ada. EaseHR explains
   the overlap. Change both dates to June 24 and try again.
5. Open **People** to see one person's requests. Use the reset arrow
   at the top and confirm, or reload to start over.

## What is real?

The buttons, searches, filters and calculations work. The names, dates,
roles and requests are examples. No email goes out. The preview makes
no API calls and stores no changes after a reload. Anyone who can open
the local demo can try every action. Never put employee records here.

The chart counts people without approved leave on each date. It cannot
tell who clocked in, was scheduled to work or went on a training trip.
A pending request keeps the count unchanged. Real leave uses separate
server rules for eligibility, balances and manager permissions.

## How to check a change

Run the [frontend and browser checks](EASEHR_ENGINEERING_PROGRESS_21.md#check-the-work)
after building. The browser test allows only local static resources for
the preview. It checks the week switch, search, approval, date conflict,
dialog dismissal, mobile width and reload. The verification test still
checks the real local email flow.

- [Shared controls](../web/src/ui.tsx) include the brand, theme switch,
  buttons, search field, dialog and table.
- [Demo rules](../web/src/demo.ts) hold only sample data and calculations.
- [Layout](../web/src/pages/preview.tsx) connects the screens.
- [Styles](../web/src/styles/workspace.css) use the [design guide](../DESIGN.md).
