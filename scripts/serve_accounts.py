"""Local account and company access. Requires the MFA role and the exact WebAuthn origin."""

from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from easehr.modules.authentication.passkey_app import (
    denied,
    dispatch,
    leave_page,
    lifespan,
    local_only,
)
from easehr.web_assets import OUTPUT, browser_page

app = FastAPI(lifespan=lifespan, openapi_url=None, redirect_slashes=False)
app.middleware("http")(local_only)
app.mount("/_next/static", StaticFiles(directory=OUTPUT / "_next/static"))

# Never forward arbitrary paths to the practice application.
OPERATIONS = {
    "key-setup": "/onboarding/key-setup",
    "key-confirm": "/onboarding/key-confirm",
    "register": "/onboarding/signup",
    "employee": "/onboarding/employee",
    "codes/replace": "/codes/replace",
    "setup": "/onboarding/setup",
    "complete": "/onboarding/complete",
    "login": "/login",
    "login/finish": "/login/finish",
    "keys/start": "/keys/add",
    "keys/finish": "/keys/add/finish",
    "sessions": "/sessions",
    "logout": "/logout",
    "logout-all": "/logout-all",
    "recovery/dispute": "/recovery/dispute",
    "recovery/claim": "/recovery/claim",
    "recovery/finish": "/recovery/finish",
}


@app.get("/")
async def account():
    response = browser_page("account.html")
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    response.headers["Permissions-Policy"] += (
        ", publickey-credentials-create=(self), publickey-credentials-get=(self)"
    )
    return response


@app.get("/icon.svg")
async def icon():
    return FileResponse(OUTPUT / "icon.svg")


@app.post("/api/v1/auth/{operation:path}")
async def account_action(request: Request, operation: str):
    target = OPERATIONS.get(operation)
    if (
        target is None
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return denied()
    return await dispatch(request, target)


COMPANY_ACTIONS = {
    "add-position": "/onboarding/add-position",
    "list": "/companies",
    "directory": "/directory",
    "cases": "/cases",
    "leave": "/leave",
    "document-list": "/documents/list",
    "document-download": "/documents/download",
    "document-upload": "/documents/upload",
    "document-revoke": "/documents/revoke",
    "leave-summary": "/leave-summary",
    "agreement-history": "/agreement-history",
    "agent-activity": "/agent-activity",
    "contract-queue": "/contract-queue",
    "attendance": "/attendance",
    "attendance-keys": "/attendance-keys",
    "applications": "/applications",
    "vacancies": "/vacancies",
    "vacancy-draft": "/vacancy-draft",
    "file-access": "/file-access",
    "policies": "/policies",
    "clock": "/clock",
    "location-groups": "/location-groups",
    "site-access": "/site-access",
    "team-calendar": "/team-calendar",
    "schedules": "/schedules",
    "partial-leave": "/partial-leave",
    "duties": "/duties",
    "geofences": "/geofences",
    "register": "/onboarding/register",
    "verify": "/onboarding/verify",
    "preview": "/onboarding/preview",
    "accept": "/onboarding/accept",
    "manage": "/onboarding/list",
    "join-policy": "/onboarding/join-policy",
    "position": "/onboarding/position",
    "archive": "/onboarding/archive",
    "invite": "/onboarding/invite",
    "approve": "/onboarding/approve",
    "cancel": "/onboarding/cancel",
}


app.add_api_route("/companies/leave", leave_page, methods=["GET"])


@app.get("/companies")
async def companies():
    response = browser_page("companies.html")
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    return response


@app.post("/api/v1/companies/{action}")
async def company_action(request: Request, action: str):
    target = COMPANY_ACTIONS.get(action)
    if (
        not target
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return denied()
    try:
        session = UUID(request.headers.get("x-easehr-session", ""))
    except ValueError:
        return denied(401)
    return await dispatch(request, target, expected_session=session)
