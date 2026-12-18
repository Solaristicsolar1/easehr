"""Separate, development-only WebAuthn browser app. Never mount on the public API."""

import json
from contextlib import asynccontextmanager
from pathlib import Path

from asyncpg import PostgresError
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from easehr.core.config import MfaSettings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.authentication.mfa import MfaService
from easehr.modules.authentication.passkeys import ORIGIN, Finish, Start, begin, finish
from easehr.modules.authentication.verification_api import _csp_hash

PAGE = Path(__file__).with_name("passkeys.html").read_text(encoding="utf8")
SCRIPT = PAGE.split("<script>")[1].split("</script>")[0]
STYLE = PAGE.split("<style>")[1].split("</style>")[0]
HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "publickey-credentials-create=(self), publickey-credentials-get=(self)",
    "Content-Security-Policy": f"default-src 'none'; script-src 'sha256-{_csp_hash(SCRIPT)}'; "
    f"style-src 'sha256-{_csp_hash(STYLE)}'; connect-src 'self'; "
    "frame-ancestors 'none'; form-action 'none'; base-uri 'none'",
}


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = MfaSettings()
    if settings.environment not in {"development", "testing"}:
        raise RuntimeError("Local passkey setup only")
    engine = create_database_engine(settings.database_url)
    try:
        app.state.service = MfaService(
            create_session_factory(engine),
            settings.mfa_key,
            LocalSmtpTransport(LocalEmailSettings()).notify_mfa,
        )
        yield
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
    return HTMLResponse(PAGE, headers=HEADERS)


@app.post("/start")
@app.post("/finish")
async def operation(request: Request):
    service = request.app.state.service
    try:
        async with service.sessions.begin() as db:
            allowed = await db.scalar(text("SELECT public.allow_passkey_source()"))
        if not allowed:
            return denied(429)
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > 65536:
                return denied(413)
            data.extend(chunk)
        if request.url.path == "/start":
            result = await begin(service, Start.model_validate_json(data))
        else:
            result = await finish(service, Finish.model_validate_json(data))
    except (ValidationError, json.JSONDecodeError):
        return denied(400)
    except (OSError, SQLAlchemyError, PostgresError):
        return denied(503)
    return JSONResponse(result, headers=HEADERS) if result else denied()
