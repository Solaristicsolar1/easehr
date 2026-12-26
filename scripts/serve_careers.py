"""Candidate-facing demo. No account routes, session cookies or document keys."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from html import escape
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from jinja2 import Environment, FileSystemLoader
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.formparsers import MultiPartException

from easehr.core.config import Settings
from easehr.database.session import create_database_engine, create_session_factory
from easehr.integrations.email.config import LocalEmailSettings
from easehr.integrations.email.smtp import LocalSmtpTransport
from easehr.modules.organisations import applications, interviews

ROOT = Path(__file__).resolve().parent / "careers"
TEMPLATE = Environment(loader=FileSystemLoader(ROOT), autoescape=True).get_template(
    "page.html"
)
MODES = {"onsite": "On site", "hybrid": "Hybrid", "remote": "Remote", "field": "Field"}
TERMS = {
    "permanent": "Permanent",
    "fixed": "Fixed term",
    "contractor": "Contractor",
    "internship": "Internship",
}
HOST = "127.0.0.1:8001"


async def retention(state):
    while True:
        try:
            await applications.cleanup(state.sessions, state.cv_store)
        except (SQLAlchemyError, OSError):
            logging.getLogger(__name__).warning(
                "Candidate cleanup failed. Retrying in one hour."
            )
        await asyncio.sleep(3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = Settings()
    if settings.environment not in {"development", "testing"}:
        raise RuntimeError("Local careers demo only")
    engine = create_database_engine(settings.database_url)
    try:
        app.state.cv_store = applications.cv_store()
        applications.key()
        app.state.sessions = create_session_factory(engine)
        app.state.send_code = LocalSmtpTransport(LocalEmailSettings()).candidate_code
        worker = (
            asyncio.create_task(retention(app.state))
            if applications.IntakeSettings().candidate_cleanup
            else None
        )
        try:
            yield
        finally:
            if worker:
                worker.cancel()
                with suppress(asyncio.CancelledError):
                    await worker
    finally:
        await engine.dispose()


app = FastAPI(lifespan=lifespan, openapi_url=None, redirect_slashes=False)


@app.middleware("http")
async def boundary(request: Request, call_next):
    if (
        not request.client
        or request.client.host not in {"127.0.0.1", "::1"}
        or request.headers.get("host") != HOST
    ):
        return Response(status_code=403)
    response = await call_next(request)
    response.headers.update(
        {
            "Cache-Control": "no-store",
            "Content-Security-Policy": "default-src 'none'; style-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "same-origin",
            "X-Robots-Tag": "noindex, nofollow",
        }
    )
    return response


def structured(company, job):
    content = job["content"]
    description = "<p>" + escape(content["summary"]) + "</p>"
    for key in ("responsibilities", "requirements"):
        if content[key]:
            description += (
                "<h2>"
                + key.title()
                + "</h2><ul>"
                + "".join("<li>" + escape(line) + "</li>" for line in content[key])
                + "</ul>"
            )
    result = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": content["title"],
        "description": description,
        "datePosted": job["posted"],
        "validThrough": job["closes"] + "T23:59:59Z",
        "hiringOrganization": {"@type": "Organization", "name": company},
        "directApply": False,
    }
    if content["engagement"] in {"contractor", "internship"}:
        result["employmentType"] = (
            "CONTRACTOR" if content["engagement"] == "contractor" else "INTERN"
        )
    if content["arrangement"] == "remote":
        result.update(
            jobLocationType="TELECOMMUTE",
            applicantLocationRequirements={"@type": "Country", "name": job["country"]},
        )
    else:
        result["jobLocation"] = {
            "@type": "Place",
            "address": {
                "@type": "PostalAddress",
                "addressLocality": content["location"],
                "addressCountry": job["country"],
            },
        }
    return result


@app.get("/careers.css")
async def stylesheet():
    return Response((ROOT / "careers.css").read_text(), media_type="text/css")


@app.get("/careers/{company:uuid}")
@app.get("/careers/{company:uuid}/{listing:uuid}")
async def page(
    request: Request,
    company: UUID,
    listing: UUID | None = None,
    after: UUID | None = None,
):
    if set(request.query_params) - {"after"} or (listing and after):
        return Response(status_code=404)
    try:
        async with request.app.state.sessions.begin() as db:
            data = await db.scalar(
                text("SELECT public.careers_page(:company,:listing,:cursor)"),
                {"company": company, "listing": listing, "cursor": after},
            )
        intake = (
            await applications.gate(
                request.app.state.sessions, company, listing, applications.key()
            )
            if data and listing
            else None
        )
    except (SQLAlchemyError, OSError):
        return HTMLResponse(
            TEMPLATE.render(error="Please try again later."), status_code=503
        )
    if not data:
        return HTMLResponse(
            TEMPLATE.render(error="This listing is unavailable or has closed."),
            status_code=404,
        )
    jobs = data["items"][:20]
    return HTMLResponse(
        TEMPLATE.render(
            company=data["company"],
            intake=intake,
            recipient=getattr(request.state, "recipient", None),
            path=f"/careers/{company}",
            jobs=jobs,
            job=jobs[0] if listing else None,
            more=len(data["items"]) > 20,
            schema=structured(data["company"], jobs[0]) if listing else None,
            modes=MODES,
            terms=TERMS,
        )
    )


@app.post("/careers/{company:uuid}/{listing:uuid}/code")
@app.post("/careers/{company:uuid}/{listing:uuid}/apply")
async def apply(request: Request, company: UUID, listing: UUID):
    if (
        request.headers.get("origin") != f"http://{HOST}"
        or request.url.query
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        or not request.headers.get("content-type", "").startswith(
            "multipart/form-data;"
        )
    ):
        return Response(status_code=403)
    try:
        async with asyncio.timeout(30):
            if request.url.path.endswith("/code"):
                request.state.recipient = await applications.issue(
                    request, company, listing
                )
                return await page(request, company, listing)
            if await applications.submit(request, company, listing):
                return HTMLResponse(TEMPLATE.render(received=True))
    except (MultiPartException, ValueError):
        pass
    except (OSError, SQLAlchemyError):
        return HTMLResponse(
            TEMPLATE.render(error="Application service unavailable. Try again later."),
            status_code=503,
        )
    return HTMLResponse(
        TEMPLATE.render(
            error="Unable to accept this application. Return to the job to request a new code. Check your details and PDF before trying again."
        ),
        status_code=400,
    )


@app.get("/interviews")
@app.post("/interviews")
async def respond(request: Request):
    from datetime import datetime
    from urllib.parse import parse_qsl
    from zoneinfo import ZoneInfo

    if request.url.query:
        return Response(status_code=404)
    if request.method == "GET":
        return HTMLResponse(TEMPLATE.render(interview=True, zones=interviews.ZONES))
    if (
        request.headers.get("origin") != f"http://{HOST}"
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
        or request.headers.get("content-type", "").split(";")[0]
        != "application/x-www-form-urlencoded"
    ):
        return Response(status_code=403)
    try:
        async with asyncio.timeout(10):
            body = bytearray()
            async for chunk in request.stream():
                if len(body) + len(chunk) > 2048:
                    raise ValueError
                body.extend(chunk)
            pairs = parse_qsl(
                body.decode("ascii"),
                keep_blank_values=True,
                strict_parsing=True,
                max_num_fields=5,
            )
            if len(dict(pairs)) != len(pairs):
                raise ValueError
            result = await interviews.reply(request.app.state.sessions, dict(pairs))
            if result:
                when = None
                if result["starts_at"]:
                    when = (
                        datetime.fromisoformat(result["starts_at"])
                        .astimezone(ZoneInfo(result["zone"]))
                        .strftime("%d %b %Y, %H:%M %Z")
                    )
                return HTMLResponse(
                    TEMPLATE.render(interview=True, reply=result, when=when)
                )
    except (ValueError, OverflowError):
        pass
    except (OSError, SQLAlchemyError):
        return HTMLResponse(
            TEMPLATE.render(
                interview=True,
                problem="Service unavailable. Check your reply status before trying again.",
            ),
            status_code=503,
        )
    return HTMLResponse(
        TEMPLATE.render(
            interview=True,
            problem="Could not save or find your reply. Check the code and dates, or check your status if you already replied.",
        ),
        status_code=400,
    )
