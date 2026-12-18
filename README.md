# EaseHR

EaseHR is an Agentic AI Workforce Operations Platform being built as a
multi-tenant modular monolith with Python, FastAPI and PostgreSQL.

## Documentation

- `docs/EASEHR_ENGINEERING_PROGRESS_02.md` contains the second engineering
  handover, including identity management, authentication security, email
  verification, the delivery roadmap and the prompt for a future coding agent.
- The handover is a historical snapshot. Its references to Phase 5.3B.1 as
  proposed and Phase 5.3B.2 as pending describe the state when it was written,
  not a substitute for inspecting the current repository.
- The original `docs/EASEHR_ENGINEERING_GUIDE.md` and additional architecture,
  security and product documents have not been created yet.

## Current implementation status

- Organisation and global user identity foundations are implemented.
- Argon2id password credentials and email-verification token lifecycle code are
  present.
- The dedicated mailer configuration, database grant migration and delivery
  abstraction are present, but their full local verification remains required.
- Mailpit infrastructure is configured and its SMTP and HTTP interfaces have
  been checked locally.
- SMTP message creation, professional email templates, reliable background
  retries, public authentication APIs and MFA remain future work.

## Local email testing

Mailpit captures EaseHR's outgoing email during local development without
delivering it to real recipients.

Start PostgreSQL and Mailpit:

```sh
docker compose up -d postgres mailpit
```

Configure the application or mail worker to use SMTP at `127.0.0.1:1025`, then
open `http://127.0.0.1:8025` to inspect captured messages.

The Compose service binds both ports to localhost. No production SMTP
credentials are required or configured for this local service.
