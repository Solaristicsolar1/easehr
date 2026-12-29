"""Disposable role-based walkthrough. No routes are installed on the account server."""

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from secrets import token_hex
from uuid import uuid4

import uvicorn
from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import SecretStr
from sqlalchemy import text

from easehr.core.config import MfaSettings, MigrationSettings, Settings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.modules.authentication.passkey_app import dispatch, lifespan
from easehr.modules.authentication.passwords import hash_password
from easehr.modules.authentication.sessions import COOKIE, issue, manage
from easehr.web_assets import OUTPUT
from scripts.serve_accounts import companies, company_action, icon, leave_page

ROOT = Path(__file__).resolve().parents[1]
HOST = "localhost:8766"
DEMO_COOKIE = "__Host-easehr-practice"
PEOPLE = {
    "hr": ("Ada", "hr"),
    "owner": ("Sam", "root_owner"),
    "employee": ("Ben", "employee"),
}


def check_settings():
    for config in (MigrationSettings(), MfaSettings(), Settings()):
        if (config.environment, config.db_host, config.db_port, config.db_name) != (
            "testing",
            "127.0.0.1",
            55432,
            "easehr_test",
        ):
            raise RuntimeError("Practice requires a disposable test database.")
    if LocalEmailSettings().smtp_port != 11025:
        raise RuntimeError("Practice requires test Mailpit.")


async def seed():
    check_settings()
    engine = create_database_engine(MigrationSettings().database_url)
    company = uuid4()
    people = {role: uuid4() for role in PEOPLE}
    try:
        async with create_session_factory(engine).begin() as db:
            if not await db.scalar(
                text("""
                SELECT current_database()='easehr_test' AND current_user='easehr_migrator'
                AND NOT EXISTS(SELECT FROM users) AND NOT EXISTS(SELECT FROM organisations)
            """)
            ):
                raise RuntimeError("Practice must start empty.")
            await db.execute(
                text("""
                INSERT INTO organisations(id,name,domain)
                VALUES(:org,'Solaris Technologies · Practice','example.com')
            """),
                {"org": company},
            )
            for index, (label, (name, role)) in enumerate(PEOPLE.items(), 1):
                uid = people[label]
                await db.execute(
                    text(
                        "INSERT INTO users(id,email,email_verified_at) VALUES(:uid,:email,now())"
                    ),
                    {"uid": uid, "email": label + "@example.com"},
                )
                await db.execute(
                    text(
                        "INSERT INTO password_credentials(user_id,password_hash) VALUES(:uid,:hash)"
                    ),
                    {
                        "uid": uid,
                        "hash": (
                            await hash_password(SecretStr(token_hex(32)))
                        ).get_secret_value(),
                    },
                )
                await db.execute(
                    text("""
                    INSERT INTO memberships(organisation_id,user_id,display_name,role,employee_number)
                    VALUES(:org,:uid,:name,:role,:num)
                """),
                    {
                        "org": company,
                        "uid": uid,
                        "name": name,
                        "role": role,
                        "num": f"E-{index:06d}",
                    },
                )
    finally:
        await engine.dispose()
    os.environ["EASEHR_RECRUITMENT_COMPANIES"] = f'["{company}"]'
    return people


def practice_app():
    @asynccontextmanager
    async def start(app):
        app.state.people = await seed()
        os.environ.pop("EASEHR_MIGRATOR_PASSWORD", None)
        async with lifespan(app):
            yield

    app = FastAPI(lifespan=start, openapi_url=None, redirect_slashes=False)
    app.mount("/_next/static", StaticFiles(directory=OUTPUT / "_next/static"))

    @app.middleware("http")
    async def local(request: Request, call_next):
        if (
            not request.client
            or request.client.host != "127.0.0.1"
            or request.headers.get("host") != HOST
            or request.url.query
            or (
                request.method == "POST"
                and (
                    request.headers.get("origin") != "http://" + HOST
                    or request.headers.get("sec-fetch-site", "same-origin")
                    != "same-origin"
                    or request.headers.get("content-type")
                    != (
                        "application/x-www-form-urlencoded"
                        if request.url.path.startswith("/practice/")
                        else "application/json"
                    )
                )
            )
        ):
            return Response(status_code=403)
        # Only the demo cookie may reach shared session handlers.
        cookies = [(k, v) for k, v in request.scope["headers"] if k != b"cookie"]
        token = request.cookies.get(DEMO_COOKIE, "")
        if len(token) == 64 and all(c in "0123456789abcdef" for c in token):
            cookies.append((b"cookie", f"{COOKIE}={token}".encode()))
        request.scope["headers"] = cookies
        return await call_next(request)

    app.add_api_route("/icon.svg", icon, methods=["GET"])
    app.add_api_route("/companies", companies, methods=["GET"])
    app.add_api_route("/companies/leave", leave_page, methods=["GET"])
    app.add_api_route("/api/v1/companies/{action}", company_action, methods=["POST"])

    @app.get("/")
    async def chooser():
        return HTMLResponse(
            (ROOT / "scripts/practice.html").read_text(),
            headers={
                "Cache-Control": "no-store",
                "Referrer-Policy": "same-origin",
                "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'",
            },
        )

    @app.post("/api/v1/auth/sessions")
    async def sessions(request: Request):
        return await dispatch(request, "/sessions")

    @app.post("/practice/{role}")
    async def choose(request: Request, role: str):
        if role not in PEOPLE:
            return Response(status_code=404)
        async with app.state.service.sessions.begin() as db:
            old = request.cookies.get(COOKIE)
            if old:
                await manage(db, old, "logout")
            # Simulate fresh MFA for all three personas. Membership still governs access.
            grant = await issue(
                db,
                app.state.people[role],
                "passkey",
                "Practice",
                "",
                bound_pair=True,
            )
        response = RedirectResponse(
            "/companies#home", status_code=303, headers={"Cache-Control": "no-store"}
        )
        response.set_cookie(
            DEMO_COOKIE,
            grant.secret.get_secret_value(),
            secure=True,
            httponly=True,
            samesite="strict",
        )
        return response

    return app


async def run():
    from scripts.serve_careers import app as careers

    servers = [
        uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=port, proxy_headers=False, access_log=False
            )
        )
        for app, port in ((practice_app(), 8766), (careers, 8001))
    ]
    tasks = [asyncio.create_task(server.serve()) for server in servers]
    try:
        while not all(server.started for server in servers):
            if any(t.done() for t in tasks):
                raise RuntimeError("Check ports 8766 and 8001.")
            await asyncio.sleep(0.1)
        print(
            "Practice only: http://localhost:8766/ | Mailpit: http://127.0.0.1:18025/ | Ctrl+C to erase practice data.",
            flush=True,
        )
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for server in servers:
            server.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)


if __name__ == "__main__":
    check_settings()
    command.upgrade(Config(str(ROOT / "alembic.ini")), "head")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        print("Practice stopped. Removing test containers.")
