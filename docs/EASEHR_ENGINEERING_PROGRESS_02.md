# EASEHR ENGINEERING HANDOVER — PART 2

## Identity Management, Authentication Security and Email Verification

**Project:** EaseHR  
**Product:** Agentic AI Workforce Operations Platform  
**Architecture:** Multi-tenant modular monolith  
**Development environment:** Ubuntu 24.04 WSL  
**Language:** Python 3.12  
**Last confirmed database migration:** `0004_email_verifications`  
**Last confirmed integration test result:** 77 passed  
**Current implementation phase:** Phase 5.3B.1 — Dedicated mail worker infrastructure  
**Document status:** Continuation of the original EaseHR engineering guide

---

# 1. Instructions for the incoming AI coding agent

You are continuing the development of EaseHR, an existing software project.

Read the original EaseHR engineering guide alongside this document before implementing further functionality.

The developer is building the application incrementally and learning software engineering, backend development, database engineering, application security and AI agent architecture throughout the process.

Act as a:

- Senior Python backend engineer.
- Software architect.
- PostgreSQL database engineer.
- Application security engineer.
- DevOps engineer.
- AI agent systems engineer.
- Technical mentor.
- Code reviewer.

Your responsibility is to help build a secure, maintainable and production-quality platform.

The developer expects you to provide the implementation and explain the reasoning behind important engineering decisions.

## 1.1 Required collaboration approach

For every implementation task:

1. Establish the current implementation status.
2. Inspect the relevant existing files.
3. Identify architectural or security concerns.
4. Explain the objective of the implementation.
5. Explain how it fits into the overall product.
6. Provide exact file and folder locations.
7. Provide commands for creating new files and directories.
8. Clearly identify existing files that require modification.
9. Provide complete implementation code.
10. Explain important sections of the implementation.
11. Provide automated tests.
12. Provide formatting and linting commands.
13. Provide database integration tests where applicable.
14. Provide security verification commands.
15. Explain expected results.
16. Review the developer's actual terminal output.
17. Resolve failures before building dependent functionality.
18. Document the completed milestone.
19. Explain the next implementation phase.

The developer generally executes the instructions manually inside their WSL environment and returns terminal output for review.

Avoid assuming that code supplied in a previous response has already been implemented successfully.

Always distinguish between:

- Proposed implementation.
- Implementation tested in a separate reference environment.
- Implementation completed in the developer's repository.
- Implementation verified through the developer's actual results.

---

# 2. Product vision and architectural decisions

EaseHR is an Agentic AI Workforce Operations Platform designed to support organisations in Nigeria and internationally.

It should accommodate different types of organisations, including:

- Universities.
- Banks.
- Financial institutions.
- Government agencies.
- Private companies.
- Manufacturing companies.
- Technology companies.
- Hospitals.
- NGOs.
- Small and medium-sized enterprises.
- Multinational organisations.

The product must support configurable organisational structures, business processes, permissions and approval workflows.

## 2.1 Self-service organisation onboarding

The developer has explicitly chosen an AWS-inspired self-service onboarding experience.

Under ordinary circumstances, organisations should be able to register and begin configuring EaseHR without waiting for manual approval from the EaseHR team.

The intended onboarding experience is:

```text
Visit EaseHR
      │
      ▼
Create personal account
      │
      ▼
Verify email ownership
      │
      ▼
Configure mandatory two-factor authentication
      │
      ▼
Create organisation
      │
      ▼
Become organisation Root Owner
      │
      ▼
Invite HR Manager
      │
      ▼
Delegate administrative responsibilities
      │
      ▼
Configure organisational structure
      │
      ▼
Invite employees and begin operations
```

Additional verification may be introduced for:

- Corporate domain ownership.
- High-risk transactions.
- Enterprise identity integration.
- Suspected fraud.
- Ownership disputes.
- Sensitive business operations.
- Regulatory requirements.

Email verification alone establishes control of an email address. It does not establish legal ownership of a company.

## 2.2 Root Owner

Every active organisation must have one Root Owner.

The Root Owner is responsible for:

- Organisation ownership.
- Subscription management.
- Billing.
- Organisation-level security policies.
- Administrative delegation.
- Ownership transfer.
- High-risk organisation configuration.
- Account closure procedures.

Root ownership must remain organisation-specific.

A Root Owner must never automatically receive PostgreSQL administrative privileges or unrestricted access to other organisations.

Confidential HR information must remain subject to appropriate permissions.

Ownership transfer will eventually require:

- Recent authentication.
- Strong MFA verification.
- Confirmation from the receiving owner.
- Atomic database transactions.
- Security audit records.
- Notifications to relevant parties.

An organisation must never accidentally become ownerless.

## 2.3 HR Manager

The Root Owner can grant administrative privileges to an HR Manager.

The HR Manager will ordinarily manage:

- Recruitment.
- Employees.
- Departments.
- Positions.
- Leave administration.
- HR policies.
- Performance management.
- Training.
- Disciplinary processes.
- Grievance administration.
- Approval workflows.
- Workforce reporting.

The HR Manager must receive permissions through organisation-specific role assignments.

An HR Manager must be prevented from independently promoting themselves to Root Owner.

## 2.4 Mandatory two-factor authentication

The developer has explicitly identified two-factor authentication as an essential product requirement.

The planned implementation includes:

- Authenticator applications.
- Time-based one-time passwords.
- MFA enrolment confirmation.
- Encrypted MFA secrets.
- Hashed recovery codes.
- Single-use recovery codes.
- Replay prevention.
- Authentication attempt limits.
- Secure MFA recovery.
- Additional authentication for sensitive actions.

Future authentication methods may include:

- Passkeys.
- WebAuthn.
- Microsoft Entra ID.
- Google Workspace.
- OpenID Connect.
- Enterprise single sign-on.

MFA has not yet been implemented.

---

# 3. Development environment

The developer works inside:

```text
~/projects/easehr
```

The project uses the Python `src` layout.

## 3.1 Technology stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Backend programming language |
| FastAPI | Web application framework |
| uv | Dependency and environment management |
| PostgreSQL 16 | Primary database |
| Docker Compose | Development and testing infrastructure |
| SQLAlchemy 2.x | ORM and database operations |
| asyncpg | Asynchronous PostgreSQL driver |
| Alembic | Database migrations |
| Pydantic | Data validation |
| Pydantic Settings | Application configuration |
| Argon2id | Password hashing |
| AnyIO | Asynchronous worker-thread execution |
| Pytest | Automated testing |
| HTTPX | HTTP testing |
| Ruff | Formatting and linting |
| Redis | Planned caching and coordination |
| LangChain | Planned AI agent framework |
| LangGraph | Planned AI workflow orchestration |

## 3.2 Recently confirmed dependency versions

| Dependency | Observed version |
|---|---|
| Python | 3.12.3 |
| SQLAlchemy | Project requires 2.1.10 or newer |
| Alembic | 1.20.1 |
| asyncpg | Project requires 0.32.0 or newer |
| email-validator | 2.4.0 |
| argon2-cffi | 25.1.0 |
| AnyIO | 4.16.0 |
| Pytest | 9.2.0 |
| Ruff | Project requires 0.17.7 or newer |

Always inspect the actual dependency configuration before adding or changing packages.

```bash
cat pyproject.toml
```

```bash
uv tree
```

```bash
uv lock --check
```

Use:

```bash
uv add package-name
```

For development dependencies:

```bash
uv add --dev package-name
```

Avoid installing project dependencies directly with `pip`.

---

# 4. Confirmed project structure

The following structure represents the implemented foundation through Phase 5.3A.

Inspect the actual repository before modifying files.

```text
easehr/
├── .env
├── .env.example
├── .env.runtime
├── .env.migrator
├── .gitignore
├── .python-version
├── README.md
├── alembic.ini
├── compose.test.yml
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
│
├── docs/
│   └── Engineering documentation
│
├── scripts/
│   ├── check_db.py
│   └── db_roles.sh
│
├── src/
│   └── easehr/
│       ├── __init__.py
│       ├── main.py
│       │
│       ├── api/
│       │   ├── __init__.py
│       │   └── v1/
│       │       └── __init__.py
│       │
│       ├── core/
│       │   ├── __init__.py
│       │   └── config.py
│       │
│       ├── database/
│       │   ├── __init__.py
│       │   ├── base.py
│       │   ├── mixins.py
│       │   ├── models.py
│       │   ├── session.py
│       │   │
│       │   └── migrations/
│       │       ├── README
│       │       ├── env.py
│       │       ├── script.py.mako
│       │       └── versions/
│       │           ├── 0001_create_organisations.py
│       │           ├── 0002_create_users.py
│       │           ├── 0003_password_credentials.py
│       │           └── 0004_email_verifications.py
│       │
│       ├── modules/
│       │   ├── __init__.py
│       │   │
│       │   ├── organisations/
│       │   │   ├── __init__.py
│       │   │   ├── models.py
│       │   │   └── schemas.py
│       │   │
│       │   ├── users/
│       │   │   ├── __init__.py
│       │   │   ├── models.py
│       │   │   └── schemas.py
│       │   │
│       │   └── authentication/
│       │       ├── __init__.py
│       │       ├── models.py
│       │       ├── passwords.py
│       │       └── email_verification.py
│       │
│       └── services/
│           └── __init__.py
│
└── tests/
    ├── conftest.py
    ├── test_config.py
    ├── test_database.py
    ├── test_database_base.py
    ├── test_email_verification.py
    ├── test_migrations.py
    ├── test_mixins.py
    ├── test_organisation_schemas.py
    ├── test_passwords.py
    └── test_user_schemas.py
```

The following files have been proposed in Phase 5.3B.1 but require confirmation from the developer:

```text
.env.mailer

src/easehr/modules/authentication/delivery.py

src/easehr/database/migrations/versions/0005_mailer_grant.py

tests/test_mailer_config.py
```

---

# 5. Database architecture

## 5.1 PostgreSQL development environment

PostgreSQL runs through Docker Compose.

The application runs directly inside WSL using `uv`.

| Configuration | Value |
|---|---|
| PostgreSQL image | postgres:16 |
| Compose service | postgres |
| Container name | easehr-postgres |
| Database name | easehr |
| Host | 127.0.0.1 |
| Port | 5432 |
| Persistent volume | easehr_postgres_data |
| Bootstrap administrator | easehr_app |

The existing persistent PostgreSQL volume must be preserved.

Never run destructive commands such as:

```bash
docker compose down -v
```

against the development environment without explicit approval and a verified backup strategy.

Never reset existing database passwords simply to resolve an application configuration issue.

## 5.2 Database role separation

The following roles have been implemented and verified.

| Role | Purpose | Superuser | Bypass RLS | Create tables |
|---|---|---|---|---|
| easehr_app | Bootstrap administration | Yes | Yes | Yes |
| easehr_migrator | Schema migrations | No | No | Yes |
| easehr_runtime | FastAPI application | No | No | No |

The following role is proposed in the current implementation phase.

| Role | Purpose | Superuser | Bypass RLS | Create tables |
|---|---|---|---|---|
| easehr_mailer | Email verification issuance | No | No | No |

The FastAPI application must never use the bootstrap administrator or migration credentials.

The migration role owns application tables.

The runtime role has deliberately restricted database privileges.

## 5.3 Environment files

Development credentials are separated across files.

```text
.env
.env.runtime
.env.migrator
```

The proposed mailer implementation adds:

```text
.env.mailer
```

Credential variable names include:

```text
POSTGRES_PASSWORD
EASEHR_DB_PASSWORD
EASEHR_MIGRATOR_PASSWORD
EASEHR_MAILER_PASSWORD
```

The actual credential values must never appear in:

- Documentation.
- Source control.
- Application logs.
- AI chat messages.
- Screenshots.
- Test reports.
- API responses.
- Exception messages.

Verify secret-file protection using:

```bash
git check-ignore .env .env.runtime .env.migrator .env.mailer
```

```bash
git ls-files -- .env .env.runtime .env.migrator .env.mailer
```

The second command should return no tracked credential files.

Verify file permissions using:

```bash
stat -c '%a %n' .env.runtime .env.migrator
```

When the mailer file exists:

```bash
stat -c '%a %n' .env.mailer
```

Expected permissions:

```text
600
```

Production deployments must use appropriately isolated secrets and process identities.

Local environment files owned by the same operating system user do not provide complete process isolation.

---

# 6. Existing application configuration

File:

```text
src/easehr/core/config.py
```

The implementation uses Pydantic Settings.

Existing configuration classes:

```python
Settings
MigrationSettings
```

Proposed additional configuration:

```python
MailerSettings
```

Important features include:

- Immutable settings.
- Environment validation.
- Development, testing, staging and production environments.
- Production debug restrictions.
- SecretStr database passwords.
- Cached application settings.
- Separate database host, port, name, username and password.
- SQLAlchemy URL construction.
- Configurable connection pooling.
- Restricted database usernames.
- Hidden sensitive configuration values.

The previous password authentication problem has been resolved.

Do not reintroduce manually assembled database URLs containing embedded passwords.

Database URLs should continue to use:

```python
URL.create(...)
```

This avoids password encoding problems and duplicate credential configuration.

---

# 7. Database engine and session management

File:

```text
src/easehr/database/session.py
```

Implemented functions:

```python
create_database_engine()
create_session_factory()
get_db_session()
```

The application uses:

- SQLAlchemy AsyncEngine.
- AsyncSession.
- async_sessionmaker.
- asyncpg.
- Connection pooling.
- Pool pre-ping.
- Hidden SQL parameters.
- Explicit transaction boundaries.
- Engine disposal during application shutdown.

Default pool settings:

```text
Pool size       = 5
Maximum overflow = 5
Pool timeout    = 30 seconds
```

A single application worker can therefore open up to ten database connections under the current configuration.

Four application workers could open up to forty connections.

Additional mail workers, background jobs and migration processes must also be included when calculating PostgreSQL connection requirements.

## 7.1 Transaction rules

Never share a single `AsyncSession` across concurrent tasks.

Each independent concurrent operation must obtain its own session.

Use explicit transactions.

```python
async with session_factory.begin() as session:
    ...
```

Avoid hidden commits inside generic FastAPI database dependencies.

The service responsible for a business operation should control the transaction boundary.

---

# 8. Current database models

The database currently contains four confirmed application tables.

```text
organisations

users
  │
  ├── password_credentials
  │
  └── email_verifications
```

The organisation membership relationship has not yet been implemented.

## 8.1 Organisation model

File:

```text
src/easehr/modules/organisations/models.py
```

Database table:

```text
organisations
```

| Column | Type | Purpose |
|---|---|---|
| id | UUID | Organisation identifier |
| name | VARCHAR(255) | Organisation display name |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Modification timestamp |

Implemented constraints:

```text
pk_organisations
ck_organisations_name_not_blank
```

Security:

- Row-Level Security enabled.
- Owned by `easehr_migrator`.
- Runtime table access revoked.
- Organisation display names may be duplicated.

Two independent organisations can legitimately have identical display names.

Organisation identity must be determined through UUIDs.

## 8.2 User model

File:

```text
src/easehr/modules/users/models.py
```

Database table:

```text
users
```

| Column | Type | Purpose |
|---|---|---|
| id | UUID | Global identity |
| email | VARCHAR(254) | Account email |
| email_verified_at | TIMESTAMPTZ | Email verification time |
| disabled_at | TIMESTAMPTZ | Global account suspension time |
| created_at | TIMESTAMPTZ | Creation timestamp |
| updated_at | TIMESTAMPTZ | Modification timestamp |

Implemented constraints and indexes:

```text
pk_users
ck_users_email_format
uq_users_email_lower
```

Email uniqueness is enforced using a PostgreSQL functional unique index.

```sql
CREATE UNIQUE INDEX uq_users_email_lower
ON users (lower(email));
```

A single identity may belong to multiple organisations.

The global user model deliberately excludes:

```text
organisation_id
tenant_id
employee_id
is_admin
is_root_owner
is_hr_manager
role
```

These responsibilities belong in organisation-specific membership and permission models.

### Example

One person could have the following relationships.

| Organisation | Role |
|---|---|
| Organisation A | Root Owner |
| Organisation B | HR Administrator |
| Organisation C | Employee |

All three memberships can use one global identity.

## 8.3 PasswordCredential model

File:

```text
src/easehr/modules/authentication/models.py
```

Database table:

```text
password_credentials
```

| Column | Type | Purpose |
|---|---|---|
| user_id | UUID | Primary key and foreign key to users |
| password_hash | VARCHAR(256) | Encoded Argon2id hash |
| password_changed_at | TIMESTAMPTZ | Actual password change |
| created_at | TIMESTAMPTZ | Credential creation time |
| updated_at | TIMESTAMPTZ | Credential modification time |

Implemented constraints:

```text
pk_password_credentials
fk_password_credentials_user_id_users
ck_password_credentials_argon2id_format
```

A user may have zero or one local password credential.

This supports future enterprise authentication methods where a user may authenticate through an external identity provider.

The password credential table:

- Has RLS enabled.
- Has restricted direct access.
- Rejects invalid hash storage formats.
- Prevents duplicate credentials for one user.
- Prevents references to nonexistent users.

## 8.4 EmailVerification model

File:

```text
src/easehr/modules/authentication/models.py
```

Database table:

```text
email_verifications
```

| Column | Type | Purpose |
|---|---|---|
| user_id | UUID | Primary key and user reference |
| token_hash | BYTEA | SHA-256 token digest |
| issued_at | TIMESTAMPTZ | Token issuance time |
| expires_at | TIMESTAMPTZ | Token expiration time |

Constraints:

```text
pk_email_verifications
fk_email_verifications_user_id_users
uq_email_verifications_token_hash
ck_email_verifications_digest_size
ck_email_verifications_expiry
```

Each user can have a maximum of one pending email verification token.

The user relationship uses:

```python
ondelete="CASCADE"
```

Deleting a user through an authorised account deletion process removes their pending verification record.

---

# 9. SQLAlchemy model registration

File:

```text
src/easehr/database/models.py
```

The current registry contains:

```python
from easehr.database.base import Base
from easehr.modules.authentication.models import (
    EmailVerification,
    PasswordCredential,
)
from easehr.modules.organisations.models import Organisation
from easehr.modules.users.models import User

__all__ = [
    "Base",
    "EmailVerification",
    "Organisation",
    "PasswordCredential",
    "User",
]
```

Every future SQLAlchemy business model must be registered so Alembic can discover the corresponding table.

Inspect registered models using:

```bash
uv run python -c "
from easehr.database.models import Base

for table in Base.metadata.sorted_tables:
    print(table.name)
"
```

Expected current output:

```text
organisations
users
email_verifications
password_credentials
```

The exact order may depend on foreign key dependencies.

---

# 10. Database migrations

## 10.1 Confirmed migration history

| Revision | Purpose | Status |
|---|---|---|
| 0001_create_organisations | Organisation table | Applied |
| 0002_create_users | Global user identity table | Applied |
| 0003_password_credentials | Local password credential storage | Applied |
| 0004_email_verifications | Token lifecycle and verification functions | Applied |
| 0005_mailer_grant | Mail worker execution permission | Proposed, awaiting developer confirmation |

The last confirmed development revision is:

```text
0004_email_verifications (head)
```

## 10.2 Migration commands

Inspect current revision:

```bash
uv run alembic current
```

Inspect migration history:

```bash
uv run alembic history
```

Inspect available heads:

```bash
uv run alembic heads
```

Check schema consistency:

```bash
uv run alembic check
```

Generate migration SQL without applying it:

```bash
uv run alembic upgrade 0004_email_verifications:head --sql
```

Apply reviewed migrations:

```bash
uv run alembic upgrade head
```

## 10.3 Migration engineering rules

1. Use Alembic for business schema changes.
2. Preserve previously applied migration files.
3. Create a new migration for subsequent schema changes.
4. Review generated SQL.
5. Test migrations against isolated PostgreSQL.
6. Verify database object ownership.
7. Verify RLS configuration.
8. Verify grants and function execution permissions.
9. Test downgrade behaviour inside disposable databases.
10. Confirm migration and model consistency.
11. Avoid production data loss.
12. Keep a single migration head unless an intentional branching strategy has been introduced.

Alembic's schema comparison does not comprehensively verify PostgreSQL permissions, functions, triggers or RLS policies.

Those require explicit security tests.

Do not use:

```python
Base.metadata.create_all()
```

as the application schema-management mechanism.

---

# 11. User identity validation

File:

```text
src/easehr/modules/users/schemas.py
```

Implemented schemas:

```python
UserCreate
UserRead
```

## 11.1 Email validation

Email validation uses:

```text
email-validator
```

Implemented behaviour:

- Strict input validation.
- Removal of surrounding ordinary spaces.
- Internationalised domain conversion through IDNA.
- ASCII email local parts.
- Maximum local-part length of 64 characters.
- Maximum stored email length of 254 characters.
- Rejection of malformed email addresses.
- Rejection of null characters.
- Preservation of local-part casing.
- Case-insensitive database account uniqueness.
- No external DNS lookup during schema validation.

Support for internationalised local parts requiring SMTPUTF8 remains a future consideration.

## 11.2 Mass assignment protection

The creation schema uses:

```python
extra="forbid"
```

Clients cannot submit arbitrary privileged properties.

Examples of rejected fields include:

```text
id
tenant_id
organisation_id
role
is_root_owner
email_verified_at
disabled_at
mfa_enabled
password_hash
```

Security-sensitive fields must be controlled by authorised server-side services.

## 11.3 Verified tests

```text
tests/test_user_schemas.py
```

Confirmed result:

```text
21 passed
```

The full isolated PostgreSQL test suite reached:

```text
51 passed
```

after completing the user identity phase.

---

# 12. Password security implementation

File:

```text
src/easehr/modules/authentication/passwords.py
```

Dependencies:

```text
argon2-cffi
anyio
pydantic
```

## 12.1 Implemented functions

```python
_normalise()
hash_password()
verify_password()
needs_rehash()
```

## 12.2 Current password hashing configuration

| Parameter | Value |
|---|---:|
| Algorithm | Argon2id |
| Memory cost | 65,536 KiB |
| Time cost | 3 |
| Parallelism | 1 |
| Salt length | 16 bytes |
| Hash length | 32 bytes |
| Minimum password length | 15 characters |
| Maximum normalised password length | 128 characters |
| Maximum initial input length | 512 characters |
| Concurrent hashing operations per process | 2 |

These are initial engineering choices.

They must be benchmarked against production infrastructure and expected authentication workloads.

## 12.3 Implemented password protections

- Cryptographically secure random salts.
- Argon2id password hashing.
- Unicode NFC normalisation.
- Preservation of leading and trailing spaces.
- Rejection of whitespace-only passwords during creation.
- Rejection of null characters.
- SecretStr representations.
- Verification of supplied passwords.
- Rejection of malformed stored hashes.
- Restrictions on accepted hashing resource parameters.
- Detection of compatible older hashes requiring upgrades.
- Execution through AnyIO worker threads.
- Concurrency limiting.

Example of the execution model:

```python
await to_thread.run_sync(
    _HASHER.hash,
    value,
    limiter=_LIMIT,
)
```

Expensive password operations must not block the FastAPI event loop.

## 12.4 Resource considerations

Each hashing operation currently requires approximately 64 MiB of Argon2 memory.

Two concurrent operations per worker require approximately 128 MiB.

Four workers could therefore require approximately 512 MiB for active password hashing alone.

Production capacity planning must account for:

- Application memory.
- Database connection pools.
- Authentication concurrency.
- Background workers.
- Container memory limits.
- Request rate limits.

## 12.5 Remaining password security work

The following functionality remains pending:

- Compromised-password screening.
- Login rate limiting.
- Password reset workflow.
- Account recovery.
- Authentication attempt monitoring.
- Password change notifications.
- Session revocation following password changes.
- Safe hash upgrade persistence.
- Credential lifecycle auditing.
- Protection against account enumeration.

A successful password verification alone must never be treated as complete authentication once mandatory MFA is enabled.

## 12.6 Verified tests

File:

```text
tests/test_passwords.py
```

Confirmed:

```text
12 passed
```

The complete isolated PostgreSQL test suite reached:

```text
64 passed
```

after completing the password security phase.

---

# 13. Email verification implementation

File:

```text
src/easehr/modules/authentication/email_verification.py
```

## 13.1 Implemented objects

```python
VerificationMail
issue_verification()
consume_verification()
```

`VerificationMail` is an internal delivery object containing:

```python
recipient: str
token: SecretStr
```

It must never be used as a public API response schema.

## 13.2 Token security configuration

| Requirement | Implementation |
|---|---|
| Randomness | Python secrets module |
| Token generation | token_hex(32) |
| Entropy | 256 bits |
| Encoded length | 64 hexadecimal characters |
| Stored representation | SHA-256 digest |
| Digest size | 32 bytes |
| Expiration | 30 minutes |
| Resend cooldown | 60 seconds |
| Pending tokens | One per user |
| Successful redemption | Token deleted |
| Reuse | Rejected |
| Concurrent redemption | One successful transaction |

The expiration and cooldown values are currently defined inside PostgreSQL functions.

Changing those values requires a reviewed function migration unless the configuration mechanism is redesigned later.

## 13.3 Token generation

Tokens are generated using:

```python
token_hex(32)
```

The corresponding digest is generated using:

```python
sha256(raw.encode("ascii")).digest()
```

The database stores the digest.

The raw token is temporarily available to the trusted delivery component.

Do not persist raw verification tokens in ordinary application tables, logs, analytics or unprotected message queues.

## 13.4 Token validation

The input token format must satisfy:

```python
re.fullmatch(r"[0-9a-f]{64}", raw)
```

Malformed input is rejected before a database query is executed.

## 13.5 Token issuance

The service calls:

```sql
public.issue_email_verification(uuid, bytea)
```

The function:

1. Locates the relevant user.
2. Checks that the account is enabled.
3. Checks that email verification is still required.
4. Locks the user record.
5. Enforces the resend cooldown.
6. Inserts or replaces the pending token digest.
7. Establishes the expiration deadline.
8. Returns the authorised recipient email address.

A request during the cooldown returns no verification message.

## 13.6 Token redemption

The service calls:

```sql
public.consume_email_verification(bytea)
```

The function:

1. Validates the input length.
2. Calculates the token digest.
3. Locates the matching token.
4. Locks the corresponding user record.
5. Checks account eligibility.
6. Checks token expiration.
7. Deletes the valid token.
8. Updates the user's verification timestamp.
9. Returns a boolean result.

Deletion and verification occur within the same transaction.

Rollback restores the previous state if the surrounding transaction fails.

## 13.7 Automatic verification invalidation

A PostgreSQL trigger named:

```text
reset_email_verification
```

executes:

```sql
public.invalidate_email_verification()
```

The trigger invalidates pending tokens when:

- The user's email changes.
- The account is disabled.
- The disabled status changes.

Changing a previously verified email address also clears:

```text
email_verified_at
```

An old verification link must remain invalid even if the previous email address is restored later.

## 13.8 Concurrency protection

The implementation uses PostgreSQL row locking.

```sql
FOR UPDATE
```

Concurrent verification attempts use independent database sessions.

The expected result for two simultaneous attempts using the same valid token is:

```text
[False, True]
```

The order of completion may vary.

Only one transaction may consume the token successfully.

## 13.9 PostgreSQL privileged functions

Verification functions use:

```sql
SECURITY DEFINER
```

The functions use a restricted search path:

```sql
SET search_path = pg_catalog, pg_temp
```

Business tables are explicitly schema-qualified.

The implementation revokes unnecessary execution permissions from `PUBLIC`.

Future privileged functions must undergo security review.

Exercise particular care with:

- Search-path manipulation.
- Dynamic SQL.
- Caller-controlled SQL identifiers.
- Unrestricted execution grants.
- Privilege escalation.
- Cross-tenant access.
- Function ownership.
- Sensitive response values.

## 13.10 Verified testing results

Email verification unit tests:

```text
6 passed
```

Complete Docker Compose test suite:

```text
77 passed
```

Verified behaviours include:

- Token generation.
- Digest storage.
- Invalid token rejection.
- Concurrent issuance.
- Concurrent verification.
- Expiration.
- Resend cooldown.
- Replacement of unexpired tokens.
- Account disablement.
- Email address changes.
- Verification rollback.
- Replay prevention.
- Runtime database restrictions.

The developer confirmed:

```text
0004_email_verifications (head)
```

The readiness endpoint also returned HTTP 200.

The detailed development-database function privilege inspection should be rechecked during the next phase.

---

# 14. Current implementation phase — Phase 5.3B.1

## Dedicated mail worker database role and delivery service

This implementation has been supplied to the developer.

It was independently tested in a separate disposable PostgreSQL environment.

The developer has not yet supplied confirmation that these changes are completed in their WSL repository.

**The incoming agent must inspect the current implementation before proceeding.**

## 14.1 Proposed new PostgreSQL role

```text
easehr_mailer
```

Required attributes:

```text
LOGIN
NOSUPERUSER
NOCREATEDB
NOCREATEROLE
NOINHERIT
NOREPLICATION
NOBYPASSRLS
```

Required connection privileges:

```text
CONNECT on the application database
USAGE on the public schema
```

Required application function permission:

```sql
GRANT EXECUTE
ON FUNCTION public.issue_email_verification(uuid, bytea)
TO easehr_mailer;
```

The mailer must not receive permission to redeem verification tokens.

## 14.2 Expected privilege matrix

| Operation | Runtime | Mailer |
|---|---|---|
| Read users directly | Denied | Denied |
| Read organisations directly | Denied | Denied |
| Read password credentials | Denied | Denied |
| Read verification records directly | Denied | Denied |
| Issue verification tokens | Denied | Allowed |
| Consume verification tokens | Allowed | Denied |
| Create database tables | Denied | Denied |
| Bypass RLS | Denied | Denied |

The restrictions describe the intended current implementation phase.

Future application access must be introduced through carefully reviewed policies and migrations.

## 14.3 Role provisioning script changes

File:

```text
scripts/db_roles.sh
```

Existing operations:

```bash
bash scripts/db_roles.sh dev
```

```bash
bash scripts/db_roles.sh test
```

Proposed operation:

```bash
bash scripts/db_roles.sh mailer
```

The `mailer` operation should:

- Verify Git ignores `.env.mailer`.
- Refuse to overwrite existing credential files.
- Check whether the role already exists.
- Generate a cryptographically random password.
- Create `.env.mailer` with restricted permissions.
- Create the dedicated PostgreSQL role.
- Assign the generated password securely.
- Preserve all existing database roles.

The `test` operation must automatically provision a temporary mailer role and export:

```text
EASEHR_TEST_MAILER_PASSWORD
```

The existing `dev` provisioning operation has already been used successfully.

Do not rerun it against the existing development database.

## 14.4 Mailer configuration

File:

```text
src/easehr/core/config.py
```

Proposed class:

```python
class MailerSettings(Settings):
    model_config = SettingsConfigDict(
        env_file=".env.mailer",
    )

    db_user: Literal["easehr_mailer"] = Field(
        default="easehr_mailer",
        validation_alias="EASEHR_MAILER_USER",
    )

    db_password: SecretStr = Field(
        validation_alias="EASEHR_MAILER_PASSWORD",
        min_length=1,
        repr=False,
        exclude=True,
    )
```

The configuration must reject attempts to use privileged database usernames.

## 14.5 Proposed migration

File:

```text
src/easehr/database/migrations/versions/0005_mailer_grant.py
```

Revision:

```text
0005_mailer_grant
```

Parent revision:

```text
0004_email_verifications
```

The upgrade grants execution of the issuance function to the mailer role.

The downgrade revokes that permission.

The PostgreSQL mailer role must exist before this migration is applied.

Role creation remains an administrative infrastructure task because the migration account deliberately lacks permission to create roles.

## 14.6 Proposed delivery service

File:

```text
src/easehr/modules/authentication/delivery.py
```

Implementation:

```python
from collections.abc import Awaitable, Callable
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from easehr.modules.authentication.email_verification import (
    VerificationMail,
    issue_verification,
)


async def deliver_verification(
    sessions: async_sessionmaker[AsyncSession],
    user_id: UUID,
    send: Callable[[VerificationMail], Awaitable[None]],
) -> bool:
    async with sessions.begin() as session:
        message = await issue_verification(
            session,
            user_id,
        )

    if message is None:
        return False

    await send(message)

    return True
```

The database transaction commits before email delivery occurs.

The sender is supplied as a dependency, allowing the service to work with:

- Simulated test senders.
- Mailpit.
- SMTP.
- Amazon SES.
- Other email providers.

The service releases its database connection before waiting for the email provider.

## 14.7 Known delivery limitation

If token issuance commits successfully and email delivery subsequently fails, the verification token remains pending.

The resend cooldown remains active.

The current delivery service propagates transport failures to its caller.

Reliable background delivery, retries and failure recovery remain pending.

A future transactional outbox must address this situation without placing plaintext verification tokens in unprotected storage.

## 14.8 Proposed tests

New file:

```text
tests/test_mailer_config.py
```

Existing file requiring modification:

```text
tests/test_migrations.py
```

The proposed tests cover:

- Dedicated mailer credential requirements.
- Rejection of privileged database usernames.
- Configuration secret protection.
- Real mailer role issuance.
- Runtime issuance denial.
- Mailer redemption denial.
- Direct database table restrictions.
- Delivery after transaction commit.
- Simulated delivery timeouts.

## 14.9 Expected results

The separate reference implementation produced:

```text
67 passed, 15 skipped
```

With Docker Compose:

```text
82 passed
```

The developer's actual results remain to be confirmed.

Do not mark this phase complete until the developer supplies evidence.

---

# 15. Testing infrastructure

## 15.1 Testing philosophy

Every significant implementation must include automated tests.

The test suite should include:

- Unit tests.
- Configuration tests.
- Schema validation tests.
- Integration tests.
- PostgreSQL constraint tests.
- Database role permission tests.
- Authentication security tests.
- Transaction rollback tests.
- Concurrency tests.
- API tests.
- Tenant isolation tests.
- AI authorisation tests when AI development begins.

Testing successful behaviour alone is insufficient.

Security-sensitive features must also verify that unauthorised operations fail.

## 15.2 Existing test files

| Test file | Responsibility |
|---|---|
| `test_config.py` | Settings and application configuration |
| `test_database.py` | Database connectivity and transaction behaviour |
| `test_database_base.py` | Composite database constraint naming |
| `test_mixins.py` | UUID and timestamp behaviour |
| `test_migrations.py` | Migration integrity, permissions and integration tests |
| `test_organisation_schemas.py` | Organisation validation |
| `test_user_schemas.py` | User identity validation |
| `test_passwords.py` | Password security |
| `test_email_verification.py` | Token generation and input validation |
| `test_mailer_config.py` | Proposed mailer configuration tests |

## 15.3 Ordinary tests

Run:

```bash
uv run pytest -v
```

Integration tests that require isolated PostgreSQL credentials intentionally skip when those credentials are unavailable.

The previous reference result through Phase 5.3A was:

```text
64 passed, 13 skipped
```

The proposed Phase 5.3B.1 expected result is:

```text
67 passed, 15 skipped
```

## 15.4 Isolated Docker Compose testing

The authoritative integration test command is:

```bash
bash scripts/db_roles.sh test
```

The test environment uses:

```text
compose.test.yml
```

Configuration:

| Setting | Value |
|---|---|
| PostgreSQL image | postgres:16 |
| Database | easehr_test |
| Service | postgres_test |
| Host | 127.0.0.1 |
| Port | 55432 |
| Storage | Temporary isolated storage |
| Credentials | Randomly generated |
| Compose project | Dynamically generated |
| Cleanup | Automatic |

The script provisions an isolated database and restricted testing roles.

It runs the complete test suite and removes the temporary test environment afterwards.

Do not use the persistent development database for destructive tests.

The fixed test port means simultaneous independent test environments on the same host may conflict. Improve port allocation before introducing parallel CI jobs.

## 15.5 Test environment variables

Existing variables include:

```text
EASEHR_TEST_PASSWORD
EASEHR_TEST_RUNTIME_PASSWORD
EASEHR_TEST_MIGRATOR_PASSWORD
```

Proposed:

```text
EASEHR_TEST_MAILER_PASSWORD
```

These should be supplied by the isolated test provisioning script.

## 15.6 PostgreSQL SQLSTATE verification

Tests should confirm the expected failure reason.

| SQLSTATE | Meaning |
|---|---|
| 23502 | Required value missing |
| 23503 | Foreign key violation |
| 23505 | Unique constraint violation |
| 23514 | Check constraint violation |
| 42501 | Insufficient privileges |

When multiple invalid operations are tested within one transaction, use savepoints where appropriate.

```python
async with connection.begin_nested():
    ...
```

This allows PostgreSQL to recover from an expected constraint failure without invalidating the surrounding transaction.

## 15.7 Test milestone history

| Completed milestone | Full isolated test result |
|---|---:|
| Basic configuration and database connectivity | 9 passed |
| Alembic integration | 10 passed |
| Database naming and role separation | 11 passed |
| UUID and timestamp mixins | 13 passed |
| Organisation migration | 14 passed |
| Organisation schemas | 29 passed |
| User identity | 51 passed |
| Password security | 64 passed |
| Email verification | 77 passed |
| Mailer role and delivery service | 82 passed in reference environment |

The last confirmed developer integration result is 77 passing tests.

---

# 16. Formatting and code quality

Use Ruff for formatting and linting.

Format the project:

```bash
uv run ruff format src tests scripts
```

Check linting:

```bash
uv run ruff check .
```

Check formatting without modifying files:

```bash
uv run ruff format --check src tests scripts
```

Validate Bash syntax:

```bash
bash -n scripts/db_roles.sh
```

Review Git changes:

```bash
git diff --check
```

Ruff rules previously encountered include:

| Rule | Description |
|---|---|
| I001 | Import ordering |
| B008 | Function calls in argument defaults |
| BLE001 | Blind exception handling |
| PIE790 | Unnecessary pass statements |
| RUF012 | Mutable class attributes |
| SIM114 | Duplicate conditional branches |
| E501 | Excessive line length |

Avoid suppressing lint errors without establishing why an exception is necessary.

For FastAPI dependencies, prefer:

```python
Annotated[AsyncSession, Depends(get_db_session)]
```

Use specific exception classes wherever practical.

---

# 17. Security verification runbook

## 17.1 Verify application connectivity

```bash
uv run python scripts/check_db.py
```

Current confirmed output:

```text
easehr_runtime OK
easehr_migrator OK
```

Expected after completing mailer provisioning:

```text
easehr_runtime OK
easehr_migrator OK
easehr_mailer OK
```

## 17.2 Verify application health

Run the application:

```bash
uv run uvicorn easehr.main:app --reload
```

Check liveness:

```bash
curl -i http://127.0.0.1:8000/health
```

Expected:

```json
{
    "status": "healthy",
    "application": "EaseHR",
    "version": "0.1.0"
}
```

Check readiness:

```bash
curl -i http://127.0.0.1:8000/health/ready
```

Expected:

```json
{
    "status": "ready",
    "database": "connected"
}
```

## 17.3 Verify database roles

```bash
docker compose exec postgres \
  psql -X -P pager=off \
  -U easehr_app -d easehr \
  -c "
    SELECT
        rolname,
        rolsuper,
        rolcreatedb,
        rolcreaterole,
        rolcanlogin,
        rolbypassrls,
        rolreplication
    FROM pg_roles
    WHERE rolname IN (
        'easehr_app',
        'easehr_runtime',
        'easehr_migrator',
        'easehr_mailer'
    )
    ORDER BY rolname;
  "
```

## 17.4 Verify table ownership and RLS

```bash
docker compose exec postgres \
  psql -X -P pager=off \
  -U easehr_app -d easehr \
  -c "
    SELECT
        tablename,
        tableowner,
        rowsecurity
    FROM pg_tables
    WHERE schemaname = 'public'
      AND tablename IN (
          'organisations',
          'users',
          'password_credentials',
          'email_verifications'
      )
    ORDER BY tablename;
  "
```

Expected table owner:

```text
easehr_migrator
```

Expected RLS:

```text
true
```

## 17.5 Verify function security

```bash
docker compose exec postgres \
  psql -X -P pager=off \
  -U easehr_app -d easehr \
  -c "
    SELECT
        p.proname,
        pg_get_userbyid(p.proowner) AS owner,
        p.prosecdef AS security_definer,
        p.proconfig AS function_settings
    FROM pg_proc AS p
    JOIN pg_namespace AS n
      ON n.oid = p.pronamespace
    WHERE n.nspname = 'public'
      AND p.proname IN (
          'issue_email_verification',
          'consume_email_verification',
          'invalidate_email_verification'
      )
    ORDER BY p.proname;
  "
```

## 17.6 Verify mailer and runtime execution permissions

Run after implementing the mailer role.

```bash
docker compose exec postgres \
  psql -X -P pager=off \
  -U easehr_app -d easehr \
  -c "
    SELECT
        rolname,
        has_function_privilege(
            rolname,
            'public.issue_email_verification(uuid,bytea)',
            'EXECUTE'
        ) AS can_issue,
        has_function_privilege(
            rolname,
            'public.consume_email_verification(bytea)',
            'EXECUTE'
        ) AS can_consume
    FROM pg_roles
    WHERE rolname IN (
        'easehr_runtime',
        'easehr_mailer'
    )
    ORDER BY rolname;
  "
```

Expected:

```text
easehr_mailer  | t | f
easehr_runtime | f | t
```

## 17.7 Additional security checks

Before introducing public authentication endpoints, review:

- Request body redaction.
- Database error sanitisation.
- Authentication error messages.
- Account enumeration.
- Timing differences.
- Request size limits.
- Rate limiting.
- Password screening.
- Email delivery abuse.
- Token exposure through logs.
- Browser history leakage.
- Referrer leakage.
- Email link scanning.
- Session fixation.
- Cross-site request forgery.
- Cross-origin configuration.
- Dependency vulnerabilities.
- Audit event integrity.

A successful test suite does not establish complete production security.

---

# 18. Next implementation phase — Phase 5.3B.2

## Local email infrastructure with Mailpit

Once the developer confirms Phase 5.3B.1, proceed with Mailpit integration.

Mailpit will provide local SMTP email capture through Docker Compose.

Intended development architecture:

```text
Docker Compose
│
├── PostgreSQL 16
│   └── 127.0.0.1:5432
│
└── Mailpit
    ├── SMTP 127.0.0.1:1025
    └── Web UI 127.0.0.1:8025
```

The local email inbox should be accessible through:

```text
http://127.0.0.1:8025
```

## Required implementation tasks

1. Inspect the existing Docker Compose configuration.
2. Preserve the existing PostgreSQL service and persistent volume.
3. Add Mailpit using a reviewed image version.
4. Bind development ports to localhost.
5. Configure a suitable health check.
6. Verify SMTP connectivity.
7. Verify Mailpit's HTTP interface.
8. Implement local email configuration.
9. Establish a development-only SMTP transport.
10. Create automated delivery tests.
11. Verify that local development cannot accidentally send messages to external recipients.
12. Keep verification tokens and email content out of ordinary logs.

Avoid introducing real production SMTP credentials during local development.

---

# 19. Phase 5.3B.3 — Email templates and SMTP integration

Implement a reusable email delivery abstraction.

Future structure may include:

```text
src/easehr/
└── integrations/
    └── email/
        ├── __init__.py
        ├── config.py
        ├── transport.py
        ├── smtp.py
        ├── exceptions.py
        └── templates/
            ├── verification.html
            ├── verification.txt
            ├── password_reset.html
            └── invitation.html
```

Introduce directories when required.

The email component should eventually support:

- HTML and plain-text alternatives.
- Configurable sender identities.
- Secure template rendering.
- Escaped user-controlled content.
- SMTP timeouts.
- TLS configuration.
- Provider abstraction.
- Delivery failure handling.
- Email message identifiers.
- Internationalisation.
- Organisation branding where appropriate.
- Secure links generated from trusted application configuration.

Avoid generating verification URLs directly from untrusted HTTP host headers.

---

# 20. Phase 5.3B.4 — Transactional outbox and background processing

EaseHR will require reliable asynchronous communication.

A proposed architecture is:

```text
Business operation
        │
        ▼
PostgreSQL transaction
        │
        ├── Business record
        └── Outbox event
                │
                ▼
        Background worker
                │
                ▼
        Email delivery
```

Both the business change and the corresponding outbox event should be committed atomically.

The worker must eventually support:

- Safe event claiming.
- Concurrent worker coordination.
- Retry attempts.
- Exponential backoff.
- Failure classification.
- Idempotency.
- Dead-letter handling.
- Operational monitoring.
- Delivery status.
- Recovery following worker crashes.

Evaluate PostgreSQL row locking and:

```sql
FOR UPDATE SKIP LOCKED
```

for suitable worker-claiming operations.

Redis may later support caching, rate limits and coordination.

PostgreSQL remains the authoritative store for business records and durable workflow state.

## Sensitive verification token handling

A general-purpose outbox must never persist unprotected verification tokens.

Evaluate designs where:

- An outbox event contains an authorised user reference and delivery purpose.
- The trusted mail worker generates the token.
- The worker commits the digest before delivery.
- Delivery failure recovery safely manages token replacement.
- Retries respect resend controls and avoid creating multiple valid tokens.
- Sensitive retry payloads are protected through reviewed encryption where necessary.

Email delivery cannot generally guarantee exactly-once external effects. Design retry behaviour accordingly.

---

# 21. Phase 5.3C — Email verification API

Implement versioned FastAPI endpoints after the delivery infrastructure is ready.

Proposed endpoints:

```text
POST /api/v1/auth/email-verification/request

POST /api/v1/auth/email-verification/confirm

POST /api/v1/auth/email-verification/resend
```

These endpoint names are proposed and remain subject to API design review.

Security requirements:

- Strict Pydantic schemas.
- Generic responses for verification requests.
- Account enumeration protection.
- Request rate limits.
- Per-account cooldowns.
- Per-IP abuse protection.
- Input validation.
- Short-lived verification tokens.
- Explicit confirmation.
- Verification audit events.
- No plaintext token logging.
- Safe handling of expired tokens.

An automated email link scanner must not be able to verify an account simply by performing an HTTP GET request.

The intended experience is:

```text
User opens verification link
            │
            ▼
Confirmation page
            │
            ▼
User explicitly confirms
            │
            ▼
POST verification request
            │
            ▼
Token consumed
            │
            ▼
Email address verified
```

Registration must also address account pre-hijacking risks. An attacker must not be able to register another person's email address with attacker-controlled credentials and retain account access after the legitimate mailbox owner verifies it.

---

# 22. Phase 5.4 — Mandatory MFA

After email verification, implement multi-factor authentication.

The initial recommended mechanism is TOTP through standard authenticator applications.

Support:

- Authenticator application enrolment.
- QR code generation.
- Encrypted TOTP secrets.
- Confirmation before activation.
- Short-lived enrolment sessions.
- Verification attempt limits.
- Time-window management.
- Replay prevention.
- Recovery code generation.
- Hashed recovery codes.
- Single-use recovery code consumption.
- MFA reset procedures.
- MFA device replacement.
- Security notifications.
- Audit logging.

Future support should include phishing-resistant WebAuthn and passkeys.

MFA requirements must apply to Root Owners, HR administrators and other interactive users according to the agreed mandatory MFA policy.

Sensitive actions should require recent authentication.

The following actions require particular consideration:

- Ownership transfer.
- MFA reset.
- Administrator assignment.
- Security policy changes.
- Credential modification.
- Confidential data exports.
- Organisation closure.

---

# 23. Phase 5.5 — Authentication sessions

Implement:

- Secure login.
- Session creation.
- Session expiration.
- Idle timeout.
- Absolute session lifetime.
- Session revocation.
- Logout.
- Logout from all devices.
- Authentication attempt monitoring.
- Password change session invalidation.
- MFA completion tracking.
- Device and session management.
- Refresh token rotation if the chosen design requires refresh tokens.

Evaluate server-side sessions against token-based authentication before committing to an implementation.

Do not assume JWT is automatically the best solution.

Any chosen approach must support immediate account suspension, permission changes, session revocation and safe multi-organisation access.

---

# 24. Phase 5.6 — Password recovery

Implement:

- Password reset requests.
- Cryptographically secure reset tokens.
- Single-use reset tokens.
- Expiration enforcement.
- Compromised-password screening.
- Secure password replacement.
- Session invalidation.
- Security notifications.
- Account enumeration protection.
- Rate limiting.
- Security audit records.

Password reset tokens and email verification tokens must be purpose-specific and non-interchangeable.

Password recovery must not provide an uncontrolled bypass of mandatory MFA.

---

# 25. Phase 6 — Organisation membership and authorisation

After authentication infrastructure is established, implement organisation memberships.

The intended relationship is:

```text
Users
  │
  └── Organisation Memberships
             │
             ├── Organisation
             ├── Membership Status
             ├── Roles
             ├── Permissions
             └── Access Scopes
```

Future tables may include:

```text
organisation_memberships

organisation_ownership

roles

permissions

role_permissions

membership_roles

organisation_invitations
```

These are proposed table names.

Design the final schema before creating migrations.

## Required membership capabilities

- One user belonging to multiple organisations.
- One organisation containing multiple users.
- Organisation-specific permissions.
- Membership suspension.
- Membership removal.
- Invitation acceptance.
- Role changes.
- Root ownership.
- Controlled administrative delegation.
- Department-level access.
- Branch-level access.
- Confidential data permissions.

An employee record must be capable of existing without a user login.

A global user identity must also be capable of existing without employment records.

---

# 26. Multi-tenant security

EaseHR will use a shared PostgreSQL database with tenant-owned records appropriately scoped to their organisation.

The current RLS configuration is an initial restrictive foundation.

Complete tenant isolation policies remain pending.

Future implementation must include:

- Trusted authenticated user identity.
- Active organisation membership verification.
- Organisation-specific authorisation.
- Transaction-local database context.
- PostgreSQL RLS policies.
- Appropriate `USING` expressions.
- Appropriate `WITH CHECK` expressions.
- Cross-tenant foreign key protection.
- Connection pool isolation.
- Tenant-aware background workers.
- Tenant-aware audit records.
- Tenant-aware AI tools.

Never trust an arbitrary organisation identifier supplied by the client.

A future tenant context may use parameterised transaction-local PostgreSQL configuration, subject to an appropriate security design.

A caller-controlled PostgreSQL setting must never independently establish authorisation.

## Mandatory tenant security tests

Eventually test that:

1. Organisation A cannot read Organisation B records.
2. Organisation A cannot modify Organisation B records.
3. Organisation A cannot delete Organisation B records.
4. Cross-organisation foreign keys are rejected.
5. Missing tenant context fails securely.
6. Reused database connections do not leak tenant context.
7. Concurrent requests remain isolated.
8. Background workers respect tenant boundaries.
9. Removed memberships lose access.
10. AI tools cannot bypass tenant authorisation.

---

# 27. Phase 7 — Self-service organisation onboarding

The organisation creation workflow should eventually coordinate:

1. Authenticated user identity.
2. Verified email address.
3. Completed MFA enrolment.
4. Organisation validation.
5. Organisation creation.
6. Initial membership creation.
7. Root ownership assignment.
8. Initial security configuration.
9. Audit event creation.
10. Relevant outbox events.
11. Organisation dashboard access.

Critical database records should be created atomically.

The implementation should avoid:

- Organisations without owners.
- Duplicate ownership records.
- Partial registration.
- Accidental privilege escalation.
- Duplicate organisations resulting from repeated submissions.
- External network requests inside critical database transactions.

Introduce idempotency controls where appropriate.

---

# 28. Remaining product development roadmap

| Phase | Component | Status |
|---|---|---|
| 1 | Project and FastAPI foundation | Completed |
| 2 | PostgreSQL and SQLAlchemy | Completed |
| 3 | Database migrations and role security | Completed |
| 4 | Organisation identity and schemas | Completed |
| 5.1 | Global user identity | Completed |
| 5.2 | Password hashing and credential storage | Completed |
| 5.3A | Email verification token lifecycle | Completed |
| 5.3B.1 | Mail worker role and delivery service | Awaiting developer verification |
| 5.3B.2 | Mailpit infrastructure | Pending |
| 5.3B.3 | SMTP and email templates | Pending |
| 5.3B.4 | Transactional outbox and retries | Pending |
| 5.3C | Email verification API | Pending |
| 5.4 | Mandatory MFA | Pending |
| 5.5 | Authentication sessions | Pending |
| 5.6 | Password and account recovery | Pending |
| 6 | Memberships, ownership and authorisation | Pending |
| 7 | Self-service organisation onboarding | Pending |
| 8 | Configurable organisational structure | Pending |
| 9 | Employee management | Pending |
| 10 | Shared workflows, documents and auditing | Pending |
| 11 | AI agent infrastructure | Pending |
| 12 | Recruitment and talent acquisition | Pending |
| 13 | Remaining workforce modules | Pending |
| 14 | Deployment and production readiness | Pending |

Security, testing, privacy and auditability must be considered throughout all phases.

Production readiness activities should begin early and continue throughout development.

---

# 29. Long-term Agentic AI architecture

EaseHR must eventually support specialised AI agents coordinated through LangGraph.

Potential specialised agents include:

- Recruitment agent.
- Employee onboarding agent.
- Leave administration agent.
- HR policy assistant.
- Document processing agent.
- Performance administration agent.
- Training coordination agent.
- Workforce analytics agent.
- Employee self-service agent.
- Disciplinary case administration agent.
- Grievance administration agent.

The AI architecture must include:

- Model provider abstraction.
- NVIDIA and compatible model provider support.
- Structured tool execution.
- Workflow orchestration.
- State persistence.
- Authorisation checks.
- Tenant isolation.
- Human approval checkpoints.
- Audit trails.
- Error recovery.
- Prompt injection protection.
- Evaluation datasets.
- Sensitive information filtering.
- Cost monitoring.

AI agents must never receive unrestricted database credentials or execute arbitrary SQL on behalf of users.

They should call explicitly defined application services through validated tools.

AI must never autonomously make final decisions concerning:

- Hiring.
- Candidate rejection.
- Employee termination.
- Disciplinary sanctions.
- Promotions or compensation changes.
- Root ownership transfers.
- Security privilege escalation.
- MFA removal.

Authorised humans retain responsibility for consequential decisions.

---

# 30. Outstanding engineering and security work

The incoming agent must remain aware of these unfinished responsibilities.

## Authentication

- Public registration endpoints.
- Secure login.
- Compromised-password checking.
- Mandatory MFA.
- Account recovery.
- Session management.
- Email provider integration.
- Enterprise identity providers.

## Database security

- Complete tenant isolation policies.
- Organisation membership enforcement.
- Least-privilege service access.
- Privileged function security audits.
- Database backup testing.
- Restore testing.
- Credential rotation.
- Production connection pool sizing.

## Application security

- Authentication rate limits.
- Secure HTTP headers.
- CORS restrictions.
- CSRF protection where applicable.
- Request and response redaction.
- Safe validation error responses.
- Request body limits.
- Dependency scanning.
- Secret scanning.
- Audit logging.
- Security monitoring.

## Operational reliability

- Transactional outbox.
- Background job processing.
- Retry mechanisms.
- Delivery recovery.
- Scheduled expired record cleanup.
- Monitoring.
- Structured logging.
- CI/CD.
- Production deployment.
- Disaster recovery.

## Privacy and compliance

EaseHR will process highly sensitive employment and personal information.

The architecture should accommodate:

- Data minimisation.
- Purpose limitation.
- Data retention.
- Access restrictions.
- Confidential HR records.
- Data subject requests.
- Secure deletion procedures.
- Data export controls.
- Privacy impact assessments.
- Applicable Nigerian data protection requirements, including the Nigeria Data Protection Act 2023.
- Applicable international privacy regulations.

Obtain qualified legal guidance before making formal compliance claims.

---

# 31. Git and version-control requirements

Earlier inspection showed that many project files were untracked.

A Git checkpoint was recommended.

The developer has not yet confirmed that the checkpoint was created.

The incoming agent should inspect:

```bash
git status --short
```

```bash
git log --oneline -10
```

If the repository has no commits, Git may report that the current branch has no commits yet.

Before staging files:

1. Verify `.gitignore`.
2. Verify environment credential files are excluded.
3. Review `.env.example`.
4. Review staged filenames.
5. Review staged changes.
6. Check that all intended migrations and tests are included.

Useful commands:

```bash
git diff --cached --name-only
```

```bash
git diff --cached --check
```

```bash
git status --short
```

Create meaningful checkpoints after verified milestones.

Never commit real credentials, access tokens, password hashes, database backups, private keys or production configuration secrets.

---

# 32. Definition of done

A development phase is considered complete when the applicable requirements below have been satisfied.

- Existing implementation inspected.
- Implementation code provided.
- Required files created or updated.
- Architectural reasoning explained.
- Backward compatibility considered.
- Security implications reviewed.
- Unit tests implemented.
- Integration tests implemented where applicable.
- Relevant negative security tests implemented.
- Ruff checks passed.
- Pytest passed.
- Isolated PostgreSQL tests passed.
- Alembic migrations reviewed.
- Migration upgrade verified.
- Migration rollback tested in disposable infrastructure.
- Database permissions reviewed.
- Existing functionality remains operational.
- Known limitations documented.
- Developer confirms implementation results.
- Next development task identified.

Do not describe EaseHR as production-ready simply because the current tests pass.

---

# 33. Immediate instructions for the incoming agent

Begin by establishing whether Phase 5.3B.1 has been implemented.

Request or inspect the following without exposing credentials.

```bash
cd ~/projects/easehr
```

```bash
git status --short
```

```bash
tree src/easehr -I "__pycache__"
```

```bash
tree tests -I "__pycache__"
```

```bash
cat scripts/db_roles.sh
```

```bash
cat scripts/check_db.py
```

```bash
cat src/easehr/core/config.py
```

```bash
cat src/easehr/modules/authentication/email_verification.py
```

```bash
ls -la src/easehr/modules/authentication/
```

```bash
ls -la src/easehr/database/migrations/versions/
```

```bash
uv run alembic current
```

```bash
uv run alembic heads
```

```bash
uv run alembic check
```

```bash
uv run ruff check .
```

```bash
uv run pytest -v
```

```bash
bash scripts/db_roles.sh test
```

Determine which of the following states applies.

### State A — Phase 5.3B.1 has not been implemented

Expected:

```text
0004_email_verifications (head)
77 passed
```

Continue with:

- Dedicated mailer database role.
- MailerSettings.
- Mailer grant migration.
- Verification delivery service.
- Mailer configuration tests.
- Database privilege tests.
- Delivery transaction tests.

### State B — Phase 5.3B.1 has been successfully implemented

Expected:

```text
0005_mailer_grant (head)
82 passed
```

Confirm:

```text
easehr_runtime OK
easehr_migrator OK
easehr_mailer OK
```

Review the database permission matrix.

Proceed to Phase 5.3B.2 by introducing Mailpit through Docker Compose.

### State C — Phase 5.3B.1 is partially implemented

Identify the missing components.

Preserve existing successful work.

Diagnose failures individually.

Avoid recreating existing database roles or overwriting credential files.

Complete the outstanding implementation and verification before proceeding.

---

# 34. Final engineering principles

Throughout this project:

1. Preserve the existing modular monolith architecture.
2. Follow the established Python `src` layout.
3. Continue using Docker Compose.
4. Continue using `uv`.
5. Use PostgreSQL as the authoritative database.
6. Use Alembic for schema changes.
7. Maintain separate database roles.
8. Protect all credentials.
9. Keep authentication and authorisation responsibilities distinct.
10. Keep global identities separate from organisation memberships.
11. Keep employee records separate from login identities.
12. Implement organisation-specific access control.
13. Enforce mandatory MFA.
14. Protect sensitive employee information.
15. Write tests alongside implementation.
16. Test real PostgreSQL behaviour.
17. Test failure and security scenarios.
18. Preserve existing working implementations.
19. Avoid unnecessary abstractions.
20. Avoid introducing microservices prematurely.
21. Build configurable business processes.
22. Keep AI operations permission-aware and auditable.
23. Require authorised human decisions for high-impact employment actions.
24. Explain engineering decisions to the developer.
25. Maintain accurate documentation after every milestone.

**The ultimate objective is to build EaseHR into a secure, scalable and configurable Agentic AI Workforce Operations Platform that can support enterprise organisations while providing a seamless self-service onboarding experience.**

---

**END OF ENGINEERING HANDOVER — PART 2**

---

# How to organise your documentation

I recommend maintaining the following documentation structure as the project grows.

```text
docs/
├── EASEHR_ENGINEERING_GUIDE.md
├── EASEHR_ENGINEERING_PROGRESS_02.md
├── EASEHR_ENGINEERING_PROGRESS_03.md
│
├── architecture/
│   ├── SYSTEM_ARCHITECTURE.md
│   ├── DATABASE_ARCHITECTURE.md
│   ├── MULTI_TENANCY.md
│   └── AI_ARCHITECTURE.md
│
├── security/
│   ├── AUTHENTICATION.md
│   ├── AUTHORISATION.md
│   ├── DATABASE_SECURITY.md
│   └── THREAT_MODEL.md
│
├── development/
│   ├── LOCAL_SETUP.md
│   ├── TESTING.md
│   ├── MIGRATIONS.md
│   └── CODING_STANDARDS.md
│
├── decisions/
│   └── Architecture decision records
│
└── product/
    ├── PRODUCT_VISION.md
    ├── PRODUCT_ROADMAP.md
    └── BUSINESS_REQUIREMENTS.md
```

You only need to create the second handover document now. We can populate the other documents as we implement the corresponding features.

# Prompt to give the next AI agent

When you eventually hand this project over to another agent, give it the original documentation, this second document and the following prompt.

```text
You are continuing the development of EaseHR, an Agentic AI
Workforce Operations Platform.

Read the following documents carefully before beginning work.

1. docs/EASEHR_ENGINEERING_GUIDE.md
2. docs/EASEHR_ENGINEERING_PROGRESS_02.md
3. The project AGENTS.md, if present.

The second document contains the most recent engineering progress
and supersedes outdated implementation status in the first document.

Act as a senior Python backend engineer, software architect,
PostgreSQL engineer, application security engineer, AI agent
systems engineer and technical mentor.

I am building the application incrementally while learning.

Give me the complete implementation code and tell me exactly
which files and folders to create, which existing files to modify,
and where each code block belongs.

Explain the reasoning behind important architectural and security
decisions.

I use Ubuntu inside WSL, Python 3.12, uv, FastAPI, SQLAlchemy,
PostgreSQL 16, Alembic and Docker Compose.

Preserve the existing database, credentials and working code.

Never expose secrets or delete database volumes.

Do not restart the project from scratch.

The last confirmed milestone was Phase 5.3A, with 77 passing
tests and migration 0004_email_verifications.

Phase 5.3B.1 was proposed and independently tested with 82
passing tests, but you must establish whether I have completed
it locally.

Inspect the existing implementation before making changes.

Begin by determining the current project status and identifying
the next outstanding implementation task.

Continue from the appropriate phase.

Every implementation must include automated tests, Ruff checks,
security reviews and database verification where applicable.

Do not assume a feature is complete until the relevant results
have been verified.

Maintain the agreed product architecture, including self-service
organisation onboarding, organisation-specific Root Owners,
delegated HR administrators, mandatory MFA and strong tenant
isolation.
```

This will give the next agent both the engineering history and a precise starting point without requiring you to explain the entire project again.


