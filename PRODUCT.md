# EaseHR

## Platform
Responsive web application for desktop and mobile.

## Stack
FastAPI and PostgreSQL. The account and company screens, email verification page and fictional workspace use Next.js and TypeScript.

## Users
Employees and contractors check their own requests. Managers review their teams.
HR staff handle sensitive cases. Owners manage company settings.

## Product Purpose
Help people finish everyday HR tasks and reach a human when they need help.

## Operating Context
A worker may report a problem on a phone at midnight. A manager may review
a long list of requests on a shared office screen. Keep private details out
of summaries and make the current company easy to check.

## Capabilities and Constraints
Use fictional demo data. See [current capabilities](docs/PROJECT_STATUS.md)
and [planned agent boundaries](docs/EASEHR_AGENTIC_ARCHITECTURE.md).
The server checks access on every action.

## Product Principles
Show who took each action, what changed and who needs to act next.
A saved complaint and a resolved complaint are different events.
Keep human review available.

## Accessibility & Inclusion
Target WCAG 2.2 AA. Support keyboard navigation, zoom, reduced motion
and plain language. Label statuses in words.
