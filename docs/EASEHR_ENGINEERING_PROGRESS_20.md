# Phase 6.0 — What can the new website use?

EaseHR has two FastAPI apps. A feature working in the practice app still
needs a safe connection to the new website. This review covers routes
and browser security. It does not certify a production deployment.

## Main app

[Main entry point](../src/easehr/main.py) and
[email routes](../src/easehr/modules/authentication/verification_api.py)

| Method and path | Input | Success |
| --- | --- | --- |
| GET /health | None | 200 status, application and version |
| GET /health/ready | None | 200 database connected, or 503 if unavailable |
| POST /api/v1/auth/email-verification/request | JSON email | 202 generic message |
| POST /api/v1/auth/email-verification/resend | JSON email | 202 same generic message |
| POST /api/v1/auth/email-verification/confirm | JSON token | 200 message |
| GET /api/v1/auth/email-verification/confirm | Browser page | Confirmation button, omitted from OpenAPI |

The five JSON operations appear in OpenAPI. The three verification POSTs
now describe a string `message` on success and a string `detail` on handled
errors. Previously a client generator could expect a list for a 422 error.
The server actually returns a short message. The new tests check this shape
and catch changes to the main route list.

Send JSON with a known length of at most 2,048 bytes and no query string.
Use an email address for request and resend. A 202 protects privacy.
It never proves an account exists or mail arrived. The confirmation page
reads the 64-character lowercase hex token from the URL fragment and clears
it. Send it only in the POST body after the person confirms. Verification
does not sign anyone in.

| Status | Website behaviour |
| --- | --- |
| 400 or 422 | Ask the person to check their input or request a fresh link |
| 413 or 415 | Check body size, length and JSON content type |
| 429 | Respect Retry-After in seconds and disable repeat clicks |
| 503 or network failure | Show unavailable or unknown status. Avoid automatic repeat submissions |

## Local practice app

[passkey_app.py](../src/easehr/modules/authentication/passkey_app.py)
serves HTML and handles these POSTs. Some paths perform several actions.

| Area | Existing local paths |
| --- | --- |
| Sign-up, companies, positions and invitations | /onboarding/{operation_name}, /companies, /directory |
| Passkeys and sign-in | /start, /finish, /login, /login/finish |
| Sessions | /sessions, /revoke, /logout, /logout-all |
| Recovery | /recovery/request, /recovery/review, /recovery/dispute, /recovery/claim, /recovery/finish |
| Oversight | /security/activity, /security/triage, /ownership |
| People and sites | /workforce, /leave, /locations |
| PDFs | /documents/{operation_name} for upload, list, download or revoke |

Development and testing only. The app accepts loopback peers, requires
localhost:8765 as Host, rejects query strings and checks exact Origin and
JSON content type on POST. It disables OpenAPI. A browser on port 3000
has a different origin. Never proxy this app to the public, spoof those
headers or relax the checks. Its database and mail privileges differ from
the main app's. Keep those credentials separate.

## Safe migration plan

1. Put the new website in web/ with a typed API client, feature folders and
   shared accessible controls. Serve the website and approved API paths on
   one origin. Start with health and verification. Keep readiness internal.
2. Add versioned endpoints one flow at a time. Reuse the services and
   database checks. Define request, result, error and retry rules first.
   Add session identity, company selection and permitted actions before
   dashboards. Recheck membership and authority on every operation.
3. Before real sign-in, configure HTTPS, trusted hosts and proxy boundaries,
   passkey relying party and allowed origins. Require secure HttpOnly
   SameSite cookies, origin and CSRF checks, rate limits, no-store responses
   and a restrictive content security policy. Keep secrets out of logs,
   analytics, browser storage and shared caches.
4. Test revoked sessions, stale passkey proof, forged origins, wrong company,
   duplicate submissions, permission changes and unavailable services.
   Preserve download isolation, file scanning and access checks. Test real
   browser flows before exposing each feature.

Run `bash scripts/db_roles.sh test` with the isolated test services.
See [contract tests](../tests/test_frontend_contract.py) and
[verification behaviour](../tests/test_verification_api.py).
Return to the [checkpoint](PROJECT_STATUS.md).
