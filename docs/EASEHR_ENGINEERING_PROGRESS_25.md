# Phase 6.5 — Your company overview

[Manager on desktop](screenshots/dashboard-manager.jpg) · [Employee on a phone](screenshots/dashboard-employee.jpg)

Amara manages a team. When she opens a company, she can see her direct
reports and their leave requests. Another employee opens the same company
and sees their own record and annual leave balance. The screenshots use
fictional names. The running overview reads from the local database.

## Try it

1. Start the [local account server](EASEHR_ENGINEERING_PROGRESS_23.md).
   Use a disposable database and [test memberships](EASEHR_ENGINEERING_PROGRESS_24.md).
2. Sign in, select **Choose company** and pick a company. Select **All
   companies** to see your other memberships.
3. Choose a year in the leave panel, if it appears. The overview shows
   up to 100 requests with pending requests first within that set. Sign
   in again if the leave panel asks for a fresh sign-in.
4. If you are an owner, HR user or administrator with the security
   reviewer designation, use **Manage invitations**. The server checks
   who can propose, approve and cancel.

| Role | Company overview |
| --- | --- |
| Employee | Own directory entry, annual leave days available and own requests |
| Manager | Own entry, direct reports and their leave requests |
| HR | Permitted directory entries and access to employee invitations |
| Root Owner | Permitted directory entries, leave policy version and onboarding controls |
| Administrator | Permitted directory entries. Invitation actions require the security reviewer designation |

Manager and owner leave panels require a fresh sign-in with one of two
registered non-syncable keys. An employee needs a fresh sign-in with
their enrolled factor. A weaker session for a privileged role shows
the person's own directory entry.

## How the data is protected

The company overview uses the existing directory endpoint. The new
read-only leave endpoint under `/api/v1/companies/leave-summary` accepts
a company ID and a year. The server fixes the operation to a read and
compares the browser's session ID to its authenticated cookie before
using the existing PostgreSQL leave rules. It sends only the fields needed
for the panel. Managers receive dates, day counts and status. Leave
categories and balances stay private.

A changed browser session clears the overview when the server rejects a
request. Close the tab when leaving a shared device. A previously opened
page can retain an earlier view until the next request or its timeout.
The overview is read-only for leave. The existing practice interface still
handles submitting, approving and configuring leave.

## Test the change

Build the website, then run `EASEHR_TEST_WEB=1 bash scripts/db_roles.sh test`
from the repository root. The dashboard test uses PostgreSQL and Chromium
to check visibility, a weak session, another company, extra write fields
and an account switch in an open tab.
