"""Separate, development-only WebAuthn browser app. Never mount on the public API."""

import asyncio
import json
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from typing import Literal
from uuid import UUID

from asyncpg import PostgresError
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from easehr.core.config import MfaSettings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations import r2
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication import clock, passkeys, recovery
from easehr.modules.authentication.mfa import MfaService, ReplaceCodes
from easehr.modules.authentication.passkeys import (
    ORIGIN,
    AddByEmail,
    Finish,
    Start,
    begin,
    start_login,
)
from easehr.modules.authentication.sessions import (
    COOKIE,
    LIFETIME,
    Grant,
    Login,
    SessionChanged,
    authenticate,
    manage,
)
from easehr.modules.authentication.verification_api import _csp_hash
from easehr.modules.organisations import (
    applications,
    attendance,
    attendance_keys,
    complaints,
    documents,
    duties,
    file_access,
    geofences,
    interview_notices,
    leave,
    location_groups,
    locations,
    onboarding,
    partial_leave,
    policies,
    policy_answers,
    recruitment_monitor,
    schedules,
    site_access,
    team_calendar,
    vacancies,
    vacancy_drafts,
    workforce,
)
from easehr.modules.organisations.ownership import Decision, decide

PAGE = Path(__file__).with_name("passkeys.html").read_text(encoding="utf8")
LOCATIONS_PAGE = Path(__file__).with_name("locations.html").read_text(encoding="utf8")
LEAVE_PAGE = Path(__file__).with_name("leave.html").read_text(encoding="utf8")
WORKFORCE_PAGE = Path(__file__).with_name("workforce.html").read_text(encoding="utf8")
ONBOARDING_PAGE = Path(__file__).with_name("onboarding.html").read_text(encoding="utf8")
LOGIN_PAGE = Path(__file__).with_name("login.html").read_text(encoding="utf8")
SECURITY_PAGE = Path(__file__).with_name("security.html").read_text(encoding="utf8")
OWNERSHIP_PAGE = Path(__file__).with_name("ownership.html").read_text(encoding="utf8")
RECOVERY_PAGE = Path(__file__).with_name("recovery.html").read_text(encoding="utf8")
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "publickey-credentials-create=(self), publickey-credentials-get=(self)",
}


def render(html: str) -> HTMLResponse:
    script = html.split("<script>")[1].split("</script>")[0]
    style = html.split("<style>")[1].split("</style>")[0]
    policy = (
        f"default-src 'none'; script-src 'sha256-{_csp_hash(script)}'; "
        f"style-src 'sha256-{_csp_hash(style)}'; connect-src 'self'; "
        "frame-ancestors 'none'; form-action 'none'; base-uri 'none'"
    )
    return HTMLResponse(html, headers={**HEADERS, "Content-Security-Policy": policy})


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = MfaSettings()
    if settings.environment not in {"development", "testing"}:
        raise RuntimeError("Local passkey setup only")
    engine = create_database_engine(settings.database_url)
    try:
        mailer = LocalSmtpTransport(LocalEmailSettings())
        app.state.case_key = settings.case_key
        app.state.document_key = settings.document_key
        app.state.cv_store = applications.cv_store()
        app.state.document_store = r2.configured(settings.environment)
        app.state.interview_sender = mailer.interview
        app.state.onboard = mailer.onboard
        app.state.ownership_notice = mailer.notify_ownership
        app.state.service = MfaService(
            create_session_factory(engine),
            settings.mfa_key,
            mailer.notify_mfa,
            recovery_notice=mailer.notify_mfa,
        )
        secret = applications.key()
        workers = []
        app.state.recruitment = None
        if secret:
            monitor = recruitment_monitor.RecruitmentMonitor.configured()
            sessions = app.state.service.sessions
            workers.append(
                asyncio.create_task(
                    interview_notices.monitor(sessions, secret, mailer.interview)
                )
            )
            if monitor:
                app.state.recruitment = monitor
                workers.append(
                    asyncio.create_task(monitor.run(sessions, applications.tag(secret)))
                )
        try:
            yield
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            app.state.recruitment = None
    finally:
        await engine.dispose()


app = FastAPI(lifespan=lifespan, openapi_url=None, redirect_slashes=False)


def denied(status=403):
    return JSONResponse(
        {"error": "Unable to complete this operation."},
        status_code=status,
        headers=HEADERS,
    )


@app.middleware("http")
async def local_only(request: Request, call_next):
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1"}
        or request.headers.get("host") != "localhost:8765"
        or request.url.query
    ):
        return denied()
    if request.method == "POST" and (
        request.headers.get("origin") != ORIGIN
        or request.headers.get("content-type") != "application/json"
    ):
        return denied()
    return await call_next(request)


@app.get("/")
async def page():
    return render(PAGE)


@app.get("/security")
async def security_page():
    return render(SECURITY_PAGE)


@app.get("/ownership")
async def ownership_page():
    return render(OWNERSHIP_PAGE)


@app.get("/recovery")
async def recovery_page():
    return render(RECOVERY_PAGE)


@app.get("/locations")
async def locations_page():
    return render(LOCATIONS_PAGE)


@app.get("/leave")
async def leave_page():
    return render(LEAVE_PAGE)


@app.get("/workforce")
async def workforce_page():
    return render(WORKFORCE_PAGE)


@app.get("/onboarding")
async def onboarding_page():
    return render(ONBOARDING_PAGE)


@app.get("/login")
async def login_page():
    return render(LOGIN_PAGE)


class CompanyList(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Directory(CompanyList):
    organisation_id: UUID


class Activity(CompanyList):
    organisation_id: UUID | None = None
    before: int | None = Field(default=None, strict=True, ge=1, le=9223372036854775807)


class Triage(Directory):
    incident_id: UUID
    action: Literal["acknowledged", "escalated", "resolved"]


class Revoke(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: UUID


def session_response(result: dict | None):
    response = JSONResponse(result, headers=HEADERS) if result else denied(401)
    if not result or result.get("signed_out"):
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict")
    return response


@app.post("/security/activity")
@app.post("/security/triage")
@app.post("/onboarding/{operation_name}")
@app.post("/ownership")
@app.post("/recovery/request")
@app.post("/recovery/review")
@app.post("/recovery/dispute")
@app.post("/recovery/claim")
@app.post("/recovery/finish")
@app.post("/login")
@app.post("/login/finish")
@app.post("/documents/{operation_name}")
@app.post("/locations")
@app.post("/leave")
@app.post("/agreements")
@app.post("/workforce")
@app.post("/companies")
@app.post("/directory")
@app.post("/sessions")
@app.post("/revoke")
@app.post("/logout")
@app.post("/logout-all")
@app.post("/start")
@app.post("/finish")
async def operation(request: Request):
    if request.url.path == "/agreements":
        try:
            session = UUID(request.headers.get("x-easehr-session", ""))
        except ValueError:
            return denied(401)
        return await dispatch(request, request.url.path, expected_session=session)
    return await dispatch(request, request.url.path)


async def draft_events(finish_preview):
    """One bounded stream per authorized POST. Only the final frame may carry a preview."""
    events = asyncio.Queue(maxsize=5)
    clock = asyncio.get_running_loop().time
    started = clock()

    def emit(**fields):
        events.put_nowait({**fields, "ms": int((clock() - started) * 1000)})

    async def run():
        try:
            status, draft = await finish_preview(lambda stage: emit(stage=stage))
            if status == 200 and draft is not None:
                emit(status=200, draft=draft.model_dump())
            else:
                emit(status=status)
        except Exception:  # noqa: BLE001 - convert stream failures to a fixed code
            # The response has started. Never forward exception details.
            emit(status=500)

    task = asyncio.create_task(run())
    try:
        while True:
            event = await events.get()
            yield json.dumps(event) + "\n"
            if "status" in event:
                break
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)


async def dispatch(
    request: Request, path: str, *, expected_session: UUID | None = None
):
    """Run a registered local operation with the same rate and body limits."""
    service = request.app.state.service
    try:
        async with service.sessions.begin() as db:
            allowed = await db.scalar(text("SELECT public.allow_passkey_source()"))
        if not allowed:
            return denied(429)
        limit = documents.MAX_REQUEST if path == "/documents/upload" else 65536
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > limit:
                return denied(413)
            data.extend(chunk)
        agent = request.headers.get("user-agent", "")
        previous = request.cookies.get(COOKIE, "")
        if path == "/vacancy-draft":
            if expected_session is None:
                return denied(401)
            status, finish_preview = await vacancy_drafts.prepare_preview(
                service,
                previous,
                expected_session,
                vacancy_drafts.Brief.model_validate_json(data),
            )
            if finish_preview is None:
                return denied(status)
            if request.headers.get("accept") == "application/x-ndjson":
                return StreamingResponse(
                    draft_events(finish_preview),
                    media_type="application/x-ndjson",
                    headers={**HEADERS, "X-Accel-Buffering": "no"},
                )
            status, draft = await finish_preview()
            if draft is None:
                return denied(status)
            return JSONResponse(draft.model_dump(), headers=HEADERS)
        if path in {
            "/security/activity",
            "/security/triage",
            "/locations",
            "/leave",
            "/leave-summary",
            "/workforce",
            "/agreements",
            "/agreement-history",
            "/contract-queue",
            "/agent-activity",
            "/attendance",
            "/attendance-keys",
            "/clock",
            "/location-groups",
            "/site-access",
            "/team-calendar",
            "/schedules",
            "/partial-leave",
            "/duties",
            "/geofences",
            "/file-access",
            "/companies",
            "/directory",
        }:
            query = text("SELECT public.company_access(:sid,:company)")
            params = {}
            if path.startswith("/security/"):
                query = text(
                    "SELECT public.security_review(:sid,:company,:ticket,:decision,:before)"
                )
                if path == "/security/activity":
                    listing = Activity.model_validate_json(data)
                    company = listing.organisation_id
                    params = {
                        "ticket": None,
                        "decision": "list",
                        "before": listing.before,
                    }
                else:
                    change = Triage.model_validate_json(data)
                    company = change.organisation_id
                    params = {
                        "ticket": change.incident_id,
                        "decision": change.action,
                        "before": None,
                    }
            elif path == "/file-access":
                company, params = file_access.parameters(data)
                query = text(file_access.QUERY)
            elif path == "/geofences":
                company, params = geofences.parameters(data)
                query = text(geofences.QUERY)
            elif path == "/duties":
                company, params = duties.parameters(data)
                query = text(duties.QUERY)
            elif path == "/partial-leave":
                company, params = partial_leave.parameters(data)
                query = text(partial_leave.QUERY)
            elif path == "/team-calendar":
                company, params = team_calendar.parameters(data)
                query = text(team_calendar.QUERY)
            elif path == "/schedules":
                company, params = schedules.parameters(data)
                query = text(schedules.QUERY)
            elif path == "/site-access":
                company, params = site_access.parameters(data)
                query = text(site_access.QUERY)
            elif path == "/location-groups":
                company, params = location_groups.parameters(data)
                query = text(location_groups.QUERY)
            elif path == "/clock":
                operation = clock.INPUT.validate_json(data)
            elif path == "/attendance-keys":
                company, params = attendance_keys.parameters(data)
                query = text(attendance_keys.QUERY)
            elif path == "/attendance":
                company, params = attendance.parameters(data)
                query = text(attendance.QUERY)
            elif path == "/agent-activity":
                if expected_session is None:
                    return denied(401)
                company = workforce.Briefing.model_validate_json(data).organisation_id
                params = {
                    "cases": getattr(request.app.state, "case_key", None) is not None,
                    "policies": getattr(request.app.state, "document_key", None)
                    is not None,
                }
                query = text(
                    "SELECT public.agent_activity(:sid,:company,:cases,:policies)"
                )
            elif path == "/contract-queue":
                queue = workforce.ContractQueue.model_validate_json(data)
                company = queue.organisation_id
                params = {
                    "after_date": queue.after_date,
                    "after_member": queue.after_member,
                }
                query = text(
                    "SELECT public.contract_queue(:sid,:company,:after_date,:after_member)"
                )
            elif path == "/locations":
                company, params = locations.parameters(data)
                query = text(locations.QUERY)
            elif path == "/leave-summary":
                company, params = leave.summary_parameters(data)
                query = text(leave.QUERY)
            elif path == "/leave":
                company, params = leave.parameters(data)
                query = text(leave.QUERY)
            elif path in {"/agreements", "/agreement-history"}:
                operation = workforce.AgreementRequest.model_validate_json(
                    data
                ).operation
                if path == "/agreement-history" and operation.action != "history":
                    return denied()
                company = operation.organisation_id
                query = text(
                    "SELECT public.worker_agreement(:sid,:company,:member_id,:action,:version,"
                    ":relationship,:term,:starts_on,:ends_on,:before_version)"
                )
                params = {
                    key: getattr(operation, key, None)
                    for key in (
                        "member_id",
                        "action",
                        "version",
                        "relationship",
                        "term",
                        "starts_on",
                        "ends_on",
                        "before_version",
                    )
                }
            elif path == "/workforce":
                operation = workforce.Request.model_validate_json(data).operation
                company = operation.organisation_id
                query = text(
                    "SELECT public.workforce(:sid,:company,:action,:member_id,:version,:position_id,:manager_id,:after)"
                )
                params = {
                    key: getattr(operation, key, None)
                    for key in (
                        "action",
                        "member_id",
                        "version",
                        "position_id",
                        "manager_id",
                        "after",
                    )
                }
            elif path == "/directory":
                company = Directory.model_validate_json(data).organisation_id
            else:
                CompanyList.model_validate_json(data)
                company = None
            async with service.sessions.begin() as db:
                identity = await authenticate(db, previous)
                if identity is None:
                    return denied(401)
                current, _, now = identity
                if expected_session is not None and current.id != expected_session:
                    return denied(401)
                if path == "/clock":
                    result = await clock.operate(db, current, now, operation)
                else:
                    result = await db.scalar(
                        query,
                        {"sid": current.id, "company": company, **params},
                    )
                if result is None:
                    return denied()
                if path == "/directory" and expected_session is not None:
                    result["owner"] = await db.scalar(
                        text("SELECT public.owner_workspace(:sid,:company,NULL,NULL)"),
                        {"sid": current.id, "company": company},
                    )
                    # UI hint only. Each record operation rechecks access in PostgreSQL.
                    if not current.bound_pair:
                        result["record_check"] = "passkeys"
                    elif now >= current.created_at + timedelta(minutes=5):
                        result["record_check"] = "expired"
                    else:
                        result["record_check"] = "recent"
                if path == "/companies" and expected_session is not None:
                    invited, personal = (
                        await db.execute(
                            text("""SELECT public.has_invitation(:sid),
                            split_part(lower(public.lock_passkey_user(:uid)), '@', 2)
                            = ANY(CAST(:hosts AS text[]))"""),
                            {
                                "sid": current.id,
                                "uid": current.user_id,
                                "hosts": onboarding.PERSONAL_HOSTS,
                            },
                        )
                    ).one()
                    result["invited"] = invited
                    result["personal_email"] = personal
                    result["can_register"] = current.method in {"totp", "passkey"} and (
                        now < current.created_at + timedelta(minutes=5)
                    )
                current.last_seen = max(now, current.last_seen)
                if path == "/agent-activity":
                    monitor = getattr(request.app.state, "recruitment", None)
                    if monitor and company in monitor.companies:
                        secret = applications.key()
                        if secret:
                            history = await db.scalar(
                                text(
                                    "SELECT public.recruitment_activity(:sid,:company,:tag)"
                                ),
                                {
                                    "sid": current.id,
                                    "company": company,
                                    "tag": applications.tag(secret),
                                },
                            )
                            if history:
                                result["recruitment"] = history
                if path == "/leave-summary":
                    result = leave.summary(result)
                return JSONResponse(result, headers=HEADERS)
        if path == "/applications":
            result = await applications.review(
                service,
                previous,
                data,
                expected_session,
                getattr(request.app.state, "cv_store", None),
                getattr(request.app.state, "interview_sender", None),
            )
            if isinstance(result, bytes):
                return Response(
                    result,
                    media_type="application/octet-stream",
                    headers={
                        **HEADERS,
                        "Content-Disposition": 'attachment; filename="candidate-cv.pdf"',
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                        "X-Content-Type-Options": "nosniff",
                    },
                )
            return JSONResponse(result, headers=HEADERS) if result else denied()
        if path == "/vacancies":
            result = await vacancies.operate(
                service,
                previous,
                data,
                getattr(request.app.state, "document_key", None),
                expected_session,
                getattr(request.app.state, "recruitment", None),
            )
            return JSONResponse(result, headers=HEADERS) if result else denied()
        if path == "/policies":
            result = await policies.operate(
                service,
                previous,
                data,
                getattr(request.app.state, "document_key", None),
                expected_session,
            )
            return JSONResponse(result, headers=HEADERS) if result else denied()
        if path == "/cases":
            result = await complaints.operate(
                service,
                previous,
                data,
                getattr(request.app.state, "case_key", None),
                expected_session,
            )
        elif path.startswith("/documents/"):
            action = path.rsplit("/", 1)[1]
            if action not in documents.INPUTS:
                return denied()
            result = await documents.operate(
                service,
                previous,
                action,
                data,
                getattr(request.app.state, "document_key", None),
                store=getattr(request.app.state, "document_store", None),
                expected_session=expected_session,
            )
            if isinstance(result, bytes):
                return Response(
                    result,
                    media_type="application/octet-stream",
                    headers={
                        **HEADERS,
                        "Content-Disposition": 'attachment; filename="employee-document.pdf"',
                        "Content-Security-Policy": "default-src 'none'; sandbox",
                    },
                )
        elif path.startswith("/onboarding/"):
            action = path.rsplit("/", 1)[1]
            if action not in onboarding.MODELS:
                return denied()
            result = await onboarding.operate(
                service,
                previous,
                action,
                data,
                request.app.state.onboard,
                expected_session=expected_session,
            )
        elif path == "/ownership":
            result = await decide(
                service,
                previous,
                Decision.model_validate_json(data),
                request.app.state.ownership_notice,
            )
        elif path == "/recovery/request":
            result = await recovery.review(
                service, previous, recovery.Request.model_validate_json(data)
            )
        elif path == "/recovery/review":
            result = await recovery.review(
                service, previous, recovery.Review.model_validate_json(data)
            )
        elif path == "/recovery/dispute":
            result = await recovery.claim(
                service, recovery.Dispute.model_validate_json(data)
            )
        elif path == "/recovery/claim":
            result = await recovery.claim(
                service, recovery.Redeem.model_validate_json(data)
            )
        elif path == "/recovery/finish":
            result = await recovery.finish_recovery(
                service, Finish.model_validate_json(data)
            )
        elif path == "/login":
            result = await start_login(
                service, Login.model_validate_json(data), agent, previous
            )
        elif path == "/keys/add":
            result = await begin(service, AddByEmail.model_validate_json(data))
        elif path == "/codes/replace":
            result = await service.replace_codes(
                previous, ReplaceCodes.model_validate_json(data)
            )
        elif path == "/start":
            result = await begin(service, Start.model_validate_json(data))
        elif path in {"/finish", "/login/finish", "/keys/add/finish"}:
            result = await passkeys.finish(
                service,
                Finish.model_validate_json(data),
                login=path == "/login/finish",
                enrollment_only=path == "/keys/add/finish",
                agent=agent,
                previous=previous,
            )
        else:
            target = Revoke.model_validate_json(data).id if path == "/revoke" else None
            async with service.sessions.begin() as db:
                return session_response(await manage(db, previous, path[1:], target))
    except policy_answers.Limited:
        return denied(429)
    except SessionChanged:
        return denied(401)
    except (ValidationError, json.JSONDecodeError):
        return denied(400)
    except (OSError, SQLAlchemyError, PostgresError, policies.PolicyIntegrityError):
        return denied(503)
    if isinstance(result, Grant):
        response = JSONResponse({"signed_in": True}, headers=HEADERS)
        response.set_cookie(
            COOKIE,
            result.secret.get_secret_value(),
            max_age=int(LIFETIME.total_seconds()),
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
        )
        return response
    return JSONResponse(result, headers=HEADERS) if result else denied()
